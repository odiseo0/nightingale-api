import hashlib
from typing import TYPE_CHECKING
from uuid import UUID, uuid7

from src.api.accounts.application.accounts_cases import account_display_name
from src.api.accounts.domain.errors import AccountNotFound, AccountObjectNotFound
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.billing.application.charge_cases import billing_scope
from src.api.billing.application.report_cases import StorageUnavailableError
from src.api.billing.repository.dao import dao_charges, dao_payments, dao_receipts
from src.api.patients.application.patients_cases import clinical_patient
from src.core import Err, Ok, Result
from src.core.constants import TZ
from src.core.db import savepoint, transaction
from src.core.db.dao import DAOIntegrityError
from src.core.services import report_storage
from src.core.services.billing_receipts import render_receipt_pdf
from src.core.utils.utils import Empty

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


def _receipt_lines(
    receipt_id: UUID,
    payment,
    charge,
    *,
    practice_name: str | None = None,
    patient_name: str | None = None,
) -> list[str]:
    lines = [
        "Nightingale - Constancia administrativa de pago",
        "Este documento no es una factura fiscal ni una constancia de devolucion.",
        "",
        f"Comprobante: {receipt_id}",
        f"Pago: {payment.id}",
    ]
    if practice_name:
        lines.append(f"Consulta: {practice_name}")
    if patient_name:
        lines.append(f"Paciente: {patient_name}")
    lines += [
        f"Cargo: {charge.id} - {charge.description}",
        f"Origen: {payment.origin}",
        f"Importe aplicado: {payment.amount} {payment.currency}",
    ]
    if payment.source_amount is not None:
        lines.append(
            f"Importe original verificado: {payment.source_amount} VES (redondeo half-up)"
        )
    if payment.exchange_rate is not None:
        lines.append(
            f"Conversion BCV: tasa {payment.exchange_rate} del "
            f"{payment.exchange_rate_date} ({payment.exchange_rate_source})"
        )
    lines += [
        f"Fecha del pago: {payment.paid_on}",
        f"Fecha de aprobacion/registro: {payment.created_at.astimezone(TZ).isoformat()}",
        f"Metodo: {payment.method}",
        f"Referencia (parcial): {payment.reference_last4 or 'n/a'}",
        f"Estado al emitir: {payment.status}",
        f"Version: {payment.version}",
    ]
    return lines


async def read_receipt_detached(
    db: AsyncSession, account_id: UUID, payment_id: UUID
) -> Result[tuple[str, bytes], AccountObjectNotFound | StorageUnavailableError]:
    """Generate/fetch receipt keeping all storage I/O outside transaction(db)."""
    existing_key: str | None = None
    lines: list[str] = []
    receipt_id = uuid7()

    async with transaction(db):
        payment = await dao_payments.by_id_in_account(db, payment_id, account_id)
        if payment is Empty:
            return Err(AccountObjectNotFound())

        receipt = await dao_receipts.by_payment(db, payment_id)
        if receipt is not Empty:
            existing_key = receipt.storage_key
        else:
            charge = await dao_charges.by_id_in_account(
                db, payment.charge_id, account_id
            )
            if charge is Empty:
                return Err(AccountObjectNotFound())
            practice_name = await account_display_name(db, account_id)
            patient_profile = await clinical_patient(db, account_id, payment.patient_id)
            patient_name = (
                None if patient_profile is Empty else patient_profile.full_name
            )
            lines = _receipt_lines(
                receipt_id,
                payment,
                charge,
                practice_name=practice_name,
                patient_name=patient_name,
            )

    if existing_key is not None:
        try:
            return Ok(("application/pdf", await report_storage.fetch(existing_key)))
        except report_storage.StorageNotFoundError:
            return Err(AccountObjectNotFound())
        except report_storage.StorageError:
            return Err(StorageUnavailableError())

    content = render_receipt_pdf(lines)
    try:
        storage_key = await report_storage.save(account_id, receipt_id, content)
    except report_storage.StorageError:
        return Err(StorageUnavailableError())
    raced_key: str | None = None

    async with transaction(db):
        receipt = await dao_receipts.by_payment(db, payment_id)
        if receipt is not Empty:
            raced_key = receipt.storage_key
        else:
            try:
                async with savepoint(db):
                    await dao_receipts.insert_receipt(
                        db,
                        {
                            "id": receipt_id,
                            "account_id": account_id,
                            "payment_id": payment_id,
                            "storage_key": storage_key,
                            "size_bytes": len(content),
                            "sha256": hashlib.sha256(content).hexdigest(),
                        },
                    )
            except DAOIntegrityError:
                winner = await dao_receipts.by_payment(db, payment_id)
                if winner is Empty:
                    return Err(AccountObjectNotFound())
                raced_key = winner.storage_key

    if raced_key is not None:
        try:
            return Ok(("application/pdf", await report_storage.fetch(raced_key)))
        except report_storage.StorageNotFoundError:
            return Err(AccountObjectNotFound())
        except report_storage.StorageError:
            return Err(StorageUnavailableError())

    return Ok(("application/pdf", content))


async def download_receipt_for_staff(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    payment_id: UUID,
) -> Result[
    tuple[str, bytes],
    InvalidCredential
    | AccessDenied
    | AccountNotFound
    | AccountObjectNotFound
    | StorageUnavailableError,
]:
    async with transaction(db):
        scope = await billing_scope(
            db, credential, account_id, ("billing_read", "billing_review")
        )
        if isinstance(scope, Err):
            return scope

    return await read_receipt_detached(db, account_id, payment_id)

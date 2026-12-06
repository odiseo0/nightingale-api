# Diseño de contratos · P-20261117-04-clinical-documents (T07)

**Estado:** Diseño de T07 previo a la fase HTTP/sync. `docs/api-v1.md` se actualizará únicamente cuando las rutas y acciones batch se registren en FastAPI y `OPERATION_SCHEMAS` (invariante de `scripts/export_contracts.py`).

## 1. Rutas HTTP planificadas (`/v1`)

### Personal autorizado (`accounts/{account_id}`)
- `GET /v1/accounts/{account_id}/clinical-documents` (`page`, `shows`, `patientId`, `documentType`, `status`) -> `PaginatedResponse[ClinicalDocumentResponse]`
- `GET /v1/accounts/{account_id}/clinical-documents/{document_id}` -> `ClinicalDocumentResponse` (incluye ítems tipados, instantáneas y metadatos de artefactos)
- `GET /v1/accounts/{account_id}/clinical-documents/{document_id}/history` -> `PaginatedResponse[ClinicalDocumentHistoryResponse]`
- `GET /v1/accounts/{account_id}/clinical-documents/{document_id}/artifacts/{copy_kind}/download` -> descarga privada autorizada del PDF (`application/pdf`)
- `POST /v1/accounts/{account_id}/clinical-documents/{document_id}/artifacts/{copy_kind}/retry` -> reintenta renderizado PDF sin reemitir documento
- `POST /v1/accounts/{account_id}/clinical-documents/{document_id}/grants` -> emite concesión limitada del paciente (`DocumentGrantIssuedResponse`, secreto entregado una sola vez)
- `GET /v1/accounts/{account_id}/clinical-documents/{document_id}/grants` -> lista concesiones del documento (`PaginatedResponse[DocumentGrantResponse]`)
- `POST /v1/accounts/{account_id}/clinical-documents/grants/{grant_id}/revoke` -> revoca concesión del paciente
- `GET /v1/accounts/{account_id}/members/{user_id}/clinical-document-permissions` -> `MemberClinicalDocumentPermissionsResponse`

### Paciente (acceso limitado por concesión `D30`)
- `GET /v1/patient/clinical-documents` (token de concesión) -> lista documentos emitidos permitidos (excluye borradores; hereda sustituto cuando aplica)
- `GET /v1/patient/clinical-documents/{document_id}` -> proyección segura para paciente (sin notas internas ni borradores)
- `GET /v1/patient/clinical-documents/{document_id}/artifacts/{copy_kind}/download` -> descarga PDF (`patient` o `diagnostic_order`, nunca `pharmacy` exclusivo interno si no corresponde, aunque copia paciente sí)

### Verificación pública QR (`D30`, anti-enumeración)
- `GET /v1/public/clinical-documents/verify/{token}` -> `QrVerificationResponse` (`documentNumber`, `documentType`, `status`, `issuedDate`, `accountDisplayName`, `professionalPublicName`). Cero datos de paciente, medicamentos, indicaciones o exámenes; devuelve `404` uniforme ante token inválido, revocado o desconocido.

## 2. Operaciones Sync Batch (`/v1/accounts/{account_id}/sync/operations`)

- **Offline permitidas (borradores, `D29`):**
  - `CreatePrescriptionDraft` (`CreatePrescriptionDraftPayload`, `expectedVersion == 0`)
  - `UpdatePrescriptionDraft` (`UpdatePrescriptionDraftPayload`, `expectedVersion >= 1`)
  - `CreateDiagnosticOrderDraft` (`CreateDiagnosticOrderDraftPayload`, `expectedVersion == 0`)
  - `UpdateDiagnosticOrderDraft` (`UpdateDiagnosticOrderDraftPayload`, `expectedVersion >= 1`)
- **Exclusivamente online (`onlineOnlyActions`, `D29`):**
  - `EmitClinicalDocument` (`EmitClinicalDocumentPayload`, `expectedVersion >= 1`) — asigna `documentNumber`, fija instantáneas y encola generación de PDF.
  - `SupersedeClinicalDocument` (`SupersedeClinicalDocumentPayload`, `expectedVersion >= 1`) — vincula documento sustituto emitido y marca el anterior como `superseded`.
  - `VoidClinicalDocument` (`VoidClinicalDocumentPayload`, `expectedVersion >= 1`) — marca `voided` con motivo sin borrar.
  - `SetMemberClinicalDocumentPermissions` (`ClinicalDocumentPermissionsPayload`, `expectedVersion == membership_version`) — exclusivo del propietario.

## 3. Audiencia Sync, Timeline y Privacidad

- Nueva audiencia en `change_log`: `clinical_documents`.
- Borradores y documentos emitidos/sustituidos/anulados se proyectan por `clinical_documents` (nunca se incluyen bytes de PDF, tokens en claro ni secretos de concesión).
- Al emitir, se registra entrada de referencia mínima en el timeline del paciente (`patient_clinical_timelines`, sin duplicar lista de medicamentos/exámenes ni crear medicación declarada o resultados).

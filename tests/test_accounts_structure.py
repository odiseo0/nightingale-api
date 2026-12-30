try:
    from tests import test_authorization_structure as structure
except ImportError:
    import test_authorization_structure as structure


KNOWN_DAO_NAMES: dict[str, set[str]] = {
    "accounts": {
        "AccountDAO",
        "AccountMembershipDAO",
        "ProfessionalDAO",
        "AccountProfessionalDAO",
        "AccountDeviceAccessDAO",
        "AccountInvitationDAO",
    },
    "sync": {
        "AccountSyncHeadDAO",
        "OperationReceiptDAO",
        "ChangeLogDAO",
        "SyncSnapshotDAO",
        "SyncSnapshotItemDAO",
        "SyncStreamLeaseDAO",
    },
    "audit": {"AuditEventDAO"},
    "clinical_records": {
        "PatientConditionDAO",
        "PatientAllergyIntoleranceDAO",
        "ClinicalEntryDAO",
        "PatientClinicalTimelineDAO",
        "PatientNoteDAO",
        "PatientMeasurementDAO",
        "PatientImmunizationDAO",
        "PatientAntecedentDAO",
        "GeneralPhysicalExamDAO",
    },
    "encounters": {
        "ClinicalEncounterDAO",
        "EncounterDiagnosisDAO",
        "ClinicalEncounterAddendumDAO",
    },
    "patients": {
        "PatientDAO",
        "AccountPatientDAO",
        "AccountMedicalRecordSequenceDAO",
        "PatientIdentifierDAO",
        "ContactPersonDAO",
        "PatientContactRelationshipDAO",
    },
    "services": {
        "ServiceDAO",
        "ProfessionalServiceDAO",
        "ServicePriceDAO",
        "ServiceOfferPriceDAO",
    },
    "schedule": {"ScheduleRuleDAO", "ScheduleExceptionDAO", "ScheduleBlockDAO"},
    "appointments": {"AppointmentDAO", "AppointmentHistoryDAO"},
    "vademecum": {"VademecumDAO"},
    "clinical_documents": {
        "ClinicalDocumentDAO",
        "PrescriptionItemDAO",
        "DiagnosticOrderItemDAO",
        "ClinicalDocumentHistoryDAO",
        "ClinicalDocumentSequenceDAO",
        "ClinicalDocumentArtifactDAO",
        "PatientDocumentGrantDAO",
        "MedicalLeaveDetailDAO",
        "MedicalCertificateDetailDAO",
        "SpecialistReferralDetailDAO",
    },
    "inventory": {
        "InventoryLocationDAO",
        "InventorySupplierDAO",
        "InventoryItemDAO",
        "InventoryBatchDAO",
        "InventoryMovementDAO",
        "InventoryRestockOrderDAO",
        "InventoryRestockOrderItemDAO",
    },
    "ai_credits": {
        "AiCreditBalanceDAO",
        "AiCreditTopupReportDAO",
        "AiCreditTopupEvidenceDAO",
        "AiCreditLedgerDAO",
    },
    "communications": set(),
}


for _component_dir in sorted((structure.ROOT / "src/api").iterdir()):
    if not _component_dir.is_dir() or _component_dir.name.startswith("_"):
        continue
    if _component_dir.name == "authorization":
        continue
    _cls_name = (
        "".join(part.capitalize() for part in _component_dir.name.split("_"))
        + "StructureTests"
    )
    globals()[_cls_name] = type(
        _cls_name,
        (structure.AuthorizationStructureTests,),
        {
            "component": _component_dir,
            "dao_names": KNOWN_DAO_NAMES.get(_component_dir.name),
        },
    )

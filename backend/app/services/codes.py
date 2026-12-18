import random
import string

from sqlalchemy.orm import Session


def _candidate(prefix: str, length: int = 6) -> str:
    alphabet = string.ascii_uppercase + string.digits
    return f"{prefix}-{''.join(random.choices(alphabet, k=length))}"


def generate_patient_code(db: Session) -> str:
    from ..models import PatientProfile

    for _ in range(20):
        code = _candidate("PT")
        if not db.query(PatientProfile).filter(PatientProfile.patient_code == code).first():
            return code
    return _candidate("PT", 10)


def generate_doctor_code(db: Session) -> str:
    from ..models import DoctorProfile

    for _ in range(20):
        code = _candidate("DR")
        if not db.query(DoctorProfile).filter(DoctorProfile.doctor_code == code).first():
            return code
    return _candidate("DR", 10)


def generate_member_code(db: Session) -> str:
    from ..models import FamilyProfile

    for _ in range(20):
        code = _candidate("FM")
        if not db.query(FamilyProfile).filter(FamilyProfile.member_code == code).first():
            return code
    return _candidate("FM", 10)


def generate_record_code(db: Session) -> str:
    from datetime import datetime, timezone

    from ..models import MedicalRecord

    year = datetime.now(timezone.utc).year
    for _ in range(20):
        code = f"MR-{year}-{''.join(random.choices(string.ascii_uppercase + string.digits, k=6))}"
        if not db.query(MedicalRecord).filter(MedicalRecord.record_code == code).first():
            return code
    return f"MR-{year}-{''.join(random.choices(string.ascii_uppercase + string.digits, k=10))}"


def generate_prescription_code(db: Session) -> str:
    from datetime import datetime, timezone

    from ..models import Prescription

    year = datetime.now(timezone.utc).year
    for _ in range(20):
        code = f"RX-{year}-{''.join(random.choices(string.ascii_uppercase + string.digits, k=6))}"
        if not db.query(Prescription).filter(Prescription.prescription_code == code).first():
            return code
    return f"RX-{year}-{''.join(random.choices(string.ascii_uppercase + string.digits, k=10))}"


def generate_invite_code(db: Session) -> str:
    from ..models import DoctorInvitation

    for _ in range(20):
        code = _candidate("INV")
        if not db.query(DoctorInvitation).filter(DoctorInvitation.invite_code == code).first():
            return code
    return _candidate("INV", 10)

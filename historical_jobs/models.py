from pydantic import BaseModel
from datetime import datetime
from typing import Optional, List


class HistoricalJob(BaseModel):

    job_id: str
    equipment_id: str
    model_number: Optional[str] = None
    job_type: Optional[str] = None

    job_date: datetime

    technician_name: Optional[str] = None
    technician_email: Optional[str] = None
    technician_notes: Optional[str] = None

    issues_encountered: Optional[str] = None
    resolution_summary: Optional[str] = None

    outcome: Optional[str] = None


class HistoricalJobBatch(BaseModel):

    jobs: List[HistoricalJob]

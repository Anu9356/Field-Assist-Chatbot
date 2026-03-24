from pydantic import BaseModel
from datetime import datetime
from typing import Optional, List


class HistoricalJob(BaseModel):

    work_order_id: str
    equipment_id: str
    model_number: Optional[str] = None
    work_type: Optional[str] = None

    job_date: datetime

    user_notes: Optional[str] = None

    issues_encountered: Optional[str] = None
    resolution_summary: Optional[str] = None

    outcome: Optional[str] = None


class HistoricalJobBatch(BaseModel):

    jobs: List[HistoricalJob]

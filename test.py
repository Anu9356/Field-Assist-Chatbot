from job_history.job_embedder import embed_job

payload = {
    "jobs": [
        {
            "job_id": "JOB101",
            "equipment_id": "COMP-22",
            "model_number": "XR200",
            "job_type": "Maintenance",
            "job_date": "2026-03-17T17:32:15.970Z",
            "technician_name": "Mike",
            "technician_email": "mike@gmail.com",
            "technician_notes": "Compressor overheating",
            "issues_encountered": "High pressure",
            "resolution_summary": "Replaced coolant valve",
            "outcome": "Resolved"
        }
    ]
}

job = payload["jobs"][0]

text, vector = embed_job(job)

print("TEXT:\n", text)
print("\nVECTOR LENGTH:", len(vector))
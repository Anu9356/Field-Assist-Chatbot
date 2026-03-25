from typing import Dict, Tuple

from embeddings.hf_embeddings import embed_texts


def job_to_text(job: Dict) -> str:
    """
    Convert job JSON into meaningful text for embedding.
    """

    return f"""
    Equipment {job.get('equipment_id')} (Model {job.get('model_number')}) had a {job.get('job_type')} job.

    On {job.get('job_date')}, technician {job.get('technician_name')} reported:
    Notes: {job.get('technician_notes')}

    Issues encountered: {job.get('issues_encountered')}

    Resolution:
    {job.get('resolution_summary')}

    Outcome: {job.get('outcome')}
    """.strip()


def embed_job(job: Dict) -> Tuple[str, list]:
    """
    Input: single job dict
    Output: (text, embedding vector)
    """

    text = job_to_text(job)

    vector = embed_texts([text])[0]

    return text, vector
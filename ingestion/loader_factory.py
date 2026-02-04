from ingestion.pdf_loader import load_pdf
from ingestion.image_loader import load_image

def load_document(file_path: str):
    if file_path.endswith(".pdf"):
        return load_pdf(file_path)
    if file_path.endswith((".png", ".jpg", ".jpeg")):
        return load_image(file_path)
    raise ValueError("Unsupported file type")

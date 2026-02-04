def load_image(path: str):
    from paddleocr import PaddleOCR  # lazy import

    ocr = PaddleOCR(use_angle_cls=True, lang="en")
    result = ocr.ocr(path)

    text = " ".join([line[1][0] for line in result[0]])

    return [{
        "text": text,
        "page": 1
    }]



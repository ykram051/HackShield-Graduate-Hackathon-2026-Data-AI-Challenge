import json
from functools import lru_cache
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory


@lru_cache(maxsize=2)
def ocr_backend(engine):
    if engine == "windows":
        return windows_ocr
    if engine == "paddle":
        from paddleocr import PPStructureV3
        pipeline = PPStructureV3(
            device="cpu", enable_mkldnn=False, cpu_threads=2,
            use_doc_orientation_classify=False, use_doc_unwarping=False,
            use_textline_orientation=False, use_table_recognition=False, use_formula_recognition=False,
            use_chart_recognition=False, use_seal_recognition=False,
            text_detection_model_name="PP-OCRv5_mobile_det",
            text_recognition_model_name="en_PP-OCRv5_mobile_rec",
            layout_detection_model_name="PP-DocLayout-S",
        )

        def ocr_lines(path):
            for index, result in enumerate(pipeline.predict(str(path)), 1):
                payload = result.json["res"]
                yield {
                    "page": index if payload.get("page_index") is None else payload["page_index"] + 1,
                    "passages": list(payload["overall_ocr_res"]["rec_texts"]),
                    "layout_labels": [box["label"] for box in payload["layout_det_res"]["boxes"]],
                }
        return ocr_lines
    raise ValueError("unknown OCR engine")


def windows_ocr(path):
    script = Path(__file__).resolve().parents[3] / "scripts" / "read-windows-ocr.ps1"
    with TemporaryDirectory() as directory:
        prefix = Path(directory) / "page"
        run(["pdftoppm", "-r", "150", "-png", str(path), str(prefix)], check=True, timeout=30)
        pages = sorted(Path(directory).glob("page-*.png"),
                       key=lambda item: int(item.stem.rsplit("-", 1)[-1]))
        for index, image in enumerate(pages, 1):
            result = run(
                ["powershell.exe", "-NoProfile", "-File", str(script), "-Image", str(image)],
                check=True, capture_output=True, text=True, timeout=20,
            )
            yield {"page": index, "passages": json.loads(result.stdout)}

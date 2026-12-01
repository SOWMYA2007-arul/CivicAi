"""Train a civic-issue object detector (potholes, garbage piles ...) with YOLO - run on GOOGLE COLAB (GPU).

Why: pretrained COCO YOLO models have no "pothole" or "garbage pile" class, so CivicAI's
photo understanding needs a custom-trained model. Until you train one, the app reports
"detector not trained" instead of pretending.

1. Collect / download a labelled dataset in YOLO format (see docs/DATASET.md), e.g.
   public pothole and garbage datasets on Roboflow Universe or Kaggle (check each licence),
   plus your own photos from the target city labelled with Label Studio / Roboflow.
   Use class names that match CLASS_TO_CATEGORY in app/ai/vision.py:
   pothole, garbage_pile, fallen_tree, waterlogging, open_manhole, damaged_streetlight
2. Write data.yaml:
       path: /content/civic_dataset
       train: images/train
       val: images/val
       test: images/test
       names: [pothole, garbage_pile, fallen_tree, waterlogging, open_manhole, damaged_streetlight]
3. In Colab (T4 GPU):
       !pip install -q ultralytics
       !python train_yolo_colab.py --data data.yaml --epochs 60
4. Download runs/detect/civic/weights/best.pt  ->  backend/models/vision/civic_yolo.pt
   and `pip install ultralytics` on your laptop. Restart the backend.
5. Report mAP50 / mAP50-95 from the printed validation metrics (only after training!).
"""
import argparse


def main() -> None:
    from ultralytics import YOLO

    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data.yaml")
    ap.add_argument("--model", default="yolov8s.pt")
    ap.add_argument("--epochs", type=int, default=60)
    ap.add_argument("--imgsz", type=int, default=640)
    args = ap.parse_args()

    model = YOLO(args.model)
    model.train(data=args.data, epochs=args.epochs, imgsz=args.imgsz, batch=16, name="civic", patience=15)
    metrics = model.val(data=args.data, split="test")
    print(f"mAP50={metrics.box.map50:.4f}  mAP50-95={metrics.box.map:.4f}")


if __name__ == "__main__":
    main()

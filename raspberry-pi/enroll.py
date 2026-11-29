import argparse
import cv2
from face_detector import FaceDetector
from face_recognizer import FaceRecognizer
from database import add_person, delete_person_by_name, get_person_by_name, add_embedding
from config import MODEL_PATH, CAMERA_SOURCE, CONF_THRESHOLD, MARGIN


def enroll(name: str, samples: int = 3):
    name = name.strip()
    if not name:
        raise ValueError("Person name cannot be empty")
    if samples < 1:
        raise ValueError("samples must be at least 1")

    fd = FaceDetector(MODEL_PATH, device="cpu", conf_threshold=CONF_THRESHOLD, margin=MARGIN)
    fr = FaceRecognizer()

    cap = cv2.VideoCapture(CAMERA_SOURCE)
    if not cap.isOpened():
        print("Failed to open camera")
        cap.release()
        return

    person = get_person_by_name(name)
    created_person = person is None
    if created_person:
        try:
            pid = add_person(name)
        except ValueError as exc:
            cap.release()
            print(str(exc))
            return
        print(f"Created person '{name}' with id={pid}")
    else:
        pid = person[0]
        print(f"Using existing person '{name}' id={pid}")

    print("Enrollment started. Press SPACE to save a sample, Q to quit.")
    saved = 0
    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                print("Camera frame could not be read; ending enrollment.")
                break

            dets = fd.detect(frame)
            face_crop = None

            if len(dets) == 1:
                bbox = dets[0]["bbox"]
                face_crop = fd.crop(frame, bbox)
                cv2.rectangle(frame, (bbox[0], bbox[1]), (bbox[2], bbox[3]), (0, 255, 0), 2)
                if face_crop is not None:
                    cv2.imshow("crop", face_crop)
            elif len(dets) == 0:
                cv2.putText(frame, "NO FACE", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
            else:
                cv2.putText(frame, "MULTIPLE FACES - MOVE SINGLE FACE", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)

            cv2.putText(frame, f"Saved: {saved}/{samples}", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 0), 2)
            cv2.imshow("frame", frame)
            key = cv2.waitKey(1) & 0xFF
            if key == ord('q'):
                break
            if key == 32:  # SPACE
                if len(dets) == 1 and face_crop is not None:
                    emb = fr.embedding(face_crop)
                    if emb is not None:
                        add_embedding(pid, emb)
                        saved += 1
                        print(f"Saved sample {saved}/{samples}")
                    else:
                        print("Embedding generation failed; sample not saved.")
                else:
                    print("Cannot save: require exactly one face visible.")

            if saved >= samples:
                print("Desired samples collected.")
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()
        if created_person and saved == 0:
            delete_person_by_name(name)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True, help="Person name to enroll")
    parser.add_argument("--samples", type=int, default=15, help="Number of samples to collect")
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("--samples must be at least 1")
    try:
        enroll(args.name, args.samples)
    except (ValueError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()

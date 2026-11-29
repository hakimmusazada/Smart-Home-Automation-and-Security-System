import numpy as np
import torch
from facenet_pytorch import InceptionResnetV1
from torchvision import transforms
from PIL import Image


class FaceRecognizer:
    """Wraps facenet-pytorch InceptionResnetV1 to produce L2-normalized embeddings.

    Accepts OpenCV BGR face crops (numpy arrays) and returns float32 embeddings.
    Automatically uses CUDA if available.
    """

    def __init__(self, device: str = None):
        if device is None:
            self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        else:
            self.device = torch.device(device)

        # Model: InceptionResnetV1 pretrained on VGGFace2
        self.model = InceptionResnetV1(pretrained="vggface2").eval().to(self.device)

        # preprocessing: resize to 160x160, to tensor, normalize to [-1,1]
        self.input_size = (160, 160)
        self._transform = transforms.Compose([
            transforms.Resize(self.input_size),
            transforms.ToTensor(),
            transforms.Normalize(mean=[0.5, 0.5, 0.5], std=[0.5, 0.5, 0.5]),
        ])

    def _preprocess(self, face_bgr: np.ndarray):
        if face_bgr is None:
            return None
        # Convert BGR (OpenCV) -> RGB
        face_rgb = face_bgr[:, :, ::-1]
        img = Image.fromarray(face_rgb)
        tensor = self._transform(img).unsqueeze(0).to(self.device)
        return tensor

    def embedding(self, face_bgr: np.ndarray) -> np.ndarray:
        """Return a L2-normalized embedding (numpy float32) for the given BGR face crop."""
        if face_bgr is None or not isinstance(face_bgr, np.ndarray) or face_bgr.size == 0:
            return None
        if face_bgr.ndim != 3 or face_bgr.shape[2] != 3:
            return None
        try:
            tensor = self._preprocess(face_bgr)
            if tensor is None:
                return None
            with torch.no_grad():
                emb = self.model(tensor)
        except (RuntimeError, ValueError, TypeError):
            return None

        emb = emb.cpu().numpy().reshape(-1).astype(np.float32)
        # L2 normalize
        norm = np.linalg.norm(emb)
        if norm > 0:
            emb = emb / norm
        return emb


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    """Compute cosine similarity between two 1-D numpy arrays."""
    if a is None or b is None:
        return 0.0
    a = a.astype(np.float32)
    b = b.astype(np.float32)
    denom = (np.linalg.norm(a) * np.linalg.norm(b))
    if denom == 0:
        return 0.0
    return float(np.dot(a, b) / denom)


if __name__ == "__main__":
    print("FaceRecognizer loaded. Import and use FaceRecognizer in your app.")

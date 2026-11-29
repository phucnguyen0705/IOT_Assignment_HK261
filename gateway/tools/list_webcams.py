"""Liệt kê webcam laptop/PC mà OpenCV mở được và chụp thử một ảnh mỗi webcam.

    py tools\\list_webcams.py              (Windows, backend DirectShow)
    py tools\\list_webcams.py --backend msmf
Ảnh chụp thử lưu thành webcam_<số>.jpg trong thư mục hiện tại. Số webcam dùng cho "device" trong config.json.
"""
import argparse
import os

import cv2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max", type=int, default=5, help="thử các số webcam 0..max-1")
    ap.add_argument("--backend", choices=["dshow", "msmf", "any"], default="dshow")
    a = ap.parse_args()
    api = cv2.CAP_ANY
    if os.name == "nt":
        api = {"dshow": cv2.CAP_DSHOW, "msmf": cv2.CAP_MSMF}.get(a.backend, cv2.CAP_ANY)

    found = 0
    for i in range(a.max):
        cap = cv2.VideoCapture(i, api)
        if not cap.isOpened():
            cap.release()
            continue
        for _ in range(5):
            ok, frame = cap.read()
        cap.release()
        if not ok or frame is None:
            print(f"Webcam {i}: mở được nhưng không đọc được ảnh (đang bị ứng dụng khác dùng?)")
            continue
        cv2.imwrite(f"webcam_{i}.jpg", frame)
        h, w = frame.shape[:2]
        print(f"Webcam {i}: {w}x{h}, độ sáng trung bình {frame.mean():.0f}/255 -> đã lưu webcam_{i}.jpg")
        found += 1
    if not found:
        print("Không tìm thấy webcam. Kiểm tra quyền Camera của Windows, phím/nắp che camera,"
              " ứng dụng khác đang dùng camera.")


if __name__ == "__main__":
    main()

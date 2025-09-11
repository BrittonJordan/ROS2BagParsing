#!/usr/bin/env python3
"""
Sample images from a ROS 2 MCAP bag at a fixed frame rate and save as PNGs.

Works with:
  - sensor_msgs/msg/Image (uncompressed)
  - sensor_msgs/msg/CompressedImage (jpeg/png), re-encoded to .png

Install:
  pip install mcap mcap-ros2-support opencv-python-headless numpy

Examples:
  python extract_mcap_frames.py /path/to/bag.mcap --topic /camera/color/image_raw --fps 2 --out ./frames
  # List image topics first:
  python extract_mcap_frames.py /path/to/bag.mcap --list-topics
"""

from __future__ import annotations
import argparse
from pathlib import Path
import sys
import numpy as np
import cv2

from mcap_ros2.reader import read_ros2_messages  # high-level ROS 2 MCAP reader

IMAGE_TYPES = {"sensor_msgs/msg/Image", "sensor_msgs/msg/CompressedImage"}

def list_image_topics(mcap_path: Path) -> dict[str, str]:
    """
    Scan the file and return {topic: schema_name} for image topics.
    (Simple scan; fine for most bags.)
    """
    topics: dict[str, str] = {}
    for m in read_ros2_messages(str(mcap_path)):
        schema = m.schema.name
        if schema in IMAGE_TYPES:
            topics[m.channel.topic] = schema
    return topics

def ros_header_time_seconds(ros_msg) -> float | None:
    """
    Convert builtin_interfaces/Time (sec, nanosec) in msg.header.stamp to seconds.
    Returns None if header/stamp missing.
    """
    try:
        st = ros_msg.header.stamp
        return float(getattr(st, "sec", 0)) + float(getattr(st, "nanosec", 0)) * 1e-9
    except Exception:
        return None

def decode_image(schema_name: str, ros_msg) -> np.ndarray:
    """
    Convert a ROS 2 Image or CompressedImage message to a NumPy array suitable for cv2.imwrite.
    - For 'rgb8' we convert to BGR for OpenCV.
    - For grayscale 8/16-bit we preserve depth.
    """
    if schema_name == "sensor_msgs/msg/Image":
        h = ros_msg.height
        w = ros_msg.width
        step = ros_msg.step
        enc = ros_msg.encoding.lower()
        buf = memoryview(ros_msg.data).tobytes()

        if enc in ("rgb8", "bgr8"):
            # step may be > w*3; slice each row to width*3
            arr = np.frombuffer(buf, dtype=np.uint8).reshape((h, step))[:, : w * 3]
            arr = arr.reshape((h, w, 3))
            if enc == "rgb8":  # OpenCV expects BGR
                arr = arr[:, :, ::-1]
            return arr

        if enc in ("mono8",):
            arr = np.frombuffer(buf, dtype=np.uint8).reshape((h, step))[:, : w]
            return arr.reshape((h, w))

        if enc in ("mono16", "16uc1"):
            # 2 bytes per pixel; step is in bytes
            arr = np.frombuffer(buf, dtype=np.uint16).reshape((h, step // 2))[:, : w]
            return arr

        raise ValueError(f"Unsupported Image encoding: '{ros_msg.encoding}'")

    if schema_name == "sensor_msgs/msg/CompressedImage":
        # Decode compressed bytes (jpeg/png) to an image matrix
        data = np.frombuffer(ros_msg.data, dtype=np.uint8)
        img = cv2.imdecode(data, cv2.IMREAD_UNCHANGED)  # BGR or gray
        if img is None:
            raise ValueError("cv2.imdecode failed on CompressedImage data")
        return img

    raise ValueError(f"Not an image message: {schema_name}")

def main():
    ap = argparse.ArgumentParser(description="Sample frames from an MCAP at a fixed FPS.")
    ap.add_argument("--bag", default="/home/britton/Downloads/rosbag2_2025_04_24-15_05_59_0.mcap", help="Path to .mcap file OR directory containing it")
    ap.add_argument("--topic", default="/ves_camera/camera/image", help="Image topic to extract (see --list-topics)")
    ap.add_argument("--fps", default="4", type=float, help="Frames/sec to save (e.g., 1.0)")
    ap.add_argument("--out", default="frames/", help="Output directory for .png files")
    ap.add_argument("--time-source", choices=["publish", "log", "header"], default="publish",
                    help="Which timestamp to use for sampling (default: publish time)")
    ap.add_argument("--start", type=float, default=None,
                    help="Start offset in seconds (relative to first frame on chosen time source)")
    ap.add_argument("--end", type=float, default=None,
                    help="End offset in seconds (relative to first frame)")
    ap.add_argument("--list_topics", action="store_true", help="List image topics and exit")
    args = ap.parse_args()

    mcap_path = Path(args.bag)
    if mcap_path.is_dir():
        mcaps = sorted(mcap_path.glob("*.mcap"))
        if not mcaps:
            print(f"No .mcap files found in directory: {mcap_path}", file=sys.stderr)
            sys.exit(2)
        mcap_path = mcaps[0]

    if args.list_topics:
        topics = list_image_topics(mcap_path)
        if not topics:
            print("No image topics found.")
        else:
            print("Image topics:")
            for t, s in topics.items():
                print(f"  {t}  ({s})")
        return

    if not args.topic or args.fps is None:
        print("Please provide --topic and --fps (or run with --list-topics).", file=sys.stderr)
        sys.exit(2)

    filename = args.bag.split("/")[-1].replace(".mcap", "")
    outdir = Path(args.out) / filename
    outdir.mkdir(parents=True, exist_ok=True)

    dt = 1.0 / args.fps
    next_time = None
    t0 = None
    saved = 0

    for m in read_ros2_messages(str(mcap_path), topics=[args.topic]):
        schema_name = m.schema.name
        if schema_name not in IMAGE_TYPES:
            continue

        # Choose timestamp source
        if args.time_source == "publish":
            t = m.publish_time_ns * 1e-9
        elif args.time_source == "log":
            t = m.log_time_ns * 1e-9
        else:  # header
            t = ros_header_time_seconds(m.ros_msg)
            if t is None:
                # Fall back if header missing
                t = m.publish_time_ns * 1e-9

        if t0 is None:
            t0 = t
            next_time = t0

        rel = t - t0
        if args.start is not None and rel < args.start:
            continue
        if args.end is not None and rel >= args.end:
            break

        if t + 1e-12 >= next_time:
            img = decode_image(schema_name, m.ros_msg)
            fname = outdir / f"{filename}_t{int(m.publish_time_ns)}_{saved:06d}.png"
            ok = cv2.imwrite(str(fname), img)
            if not ok:
                print(f"[warn] Failed to write {fname}")
            else:
                saved += 1
            next_time += dt

    print(f"Saved {saved} frame(s) to {outdir}")

if __name__ == "__main__":
    main()

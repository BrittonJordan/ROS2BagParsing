
import os
import cv2
import re
import argparse

def make_video_from_pngs(directory, output="output.mp4", fps=30):
    # Get all png files in the directory
    files = [f for f in os.listdir(directory) if f.endswith(".png")]

    # Sort files based on the trailing number in filename
    files.sort(key=lambda f: int(re.search(r'(\d+)(?=\.png$)', f).group()))

    if not files:
        print("No PNG files found in the directory.")
        return

    # Read first image to get size
    first_frame = cv2.imread(os.path.join(directory, files[0]))
    height, width, layers = first_frame.shape

    # Define the codec and create VideoWriter
    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    out = cv2.VideoWriter(output, fourcc, fps, (width, height))

    for file in files:
        img_path = os.path.join(directory, file)
        frame = cv2.imread(img_path)

        if False:
            # display the image
            cv2.imshow('frame', frame)
            # wait for 25 ms before moving on to the next image
            if cv2.waitKey(25) & 0xFF == ord('q'):
                break

        if frame is None:
            print(f"Warning: Could not read {img_path}, skipping.")
            continue
        out.write(frame)

    cv2.destroyAllWindows()
    out.release()
    print(f"Video saved as {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Make a video from PNGs in a directory.")
    parser.add_argument("--directory", default="/home/britton/ResolveUncertainMDE/output_images/1b_0", help="Path to directory with PNG files")
    parser.add_argument("--output", default="1b.mp4", help="Output video filename (default: output.mp4)")
    parser.add_argument("--fps", type=int, default=15, help="Frames per second (default: 30)")

    args = parser.parse_args()
    make_video_from_pngs(args.directory, args.output, args.fps)

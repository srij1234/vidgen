import sys
from moviepy import VideoFileClip

def crop_to_one_second(input_path, output_path=None, start_time=0):
    """
    Crop a video to exactly 1 second.

    Args:
        input_path  : Path to the input video file.
        output_path : Path for the output file. Defaults to <input>_cropped.mp4
        start_time  : Start time in seconds (default: 0 = beginning of video).
    """
    if output_path is None:
        base = input_path.rsplit(".", 1)[0]
        ext  = input_path.rsplit(".", 1)[-1]
        output_path = f"{base}_cropped.{ext}"

    end_time = start_time + 1  # exactly 1 second

    with VideoFileClip(input_path) as clip:
        if end_time > clip.duration:
            print(f"Warning: video is shorter than {end_time}s. "
                  f"Using full duration ({clip.duration:.2f}s) from start_time.")
            end_time = clip.duration

        cropped = clip.subclipped(start_time, end_time)
        cropped.write_videofile(output_path, codec="libx264", audio_codec="aac")

    print(f"Done! Saved to: {output_path}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python crop_video.py <input_video> [output_video] [start_seconds]")
        print("Example: python crop_video.py myvideo.mp4 out.mp4 5")
        sys.exit(1)

    input_path  = sys.argv[1]
    output_path = sys.argv[2] if len(sys.argv) > 2 else None
    start_time  = float(sys.argv[3]) if len(sys.argv) > 3 else 0

    crop_to_one_second(input_path, output_path, start_time)

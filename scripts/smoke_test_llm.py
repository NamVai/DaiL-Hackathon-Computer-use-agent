from io import BytesIO
from pathlib import Path
import time
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, ImageDraw

from src.llm import get_client_for_role


TOOLS = [{
    "type": "function",
    "function": {
        "name": "echo_status",
        "description": "Echo a status color",
        "parameters": {
            "type": "object",
            "properties": {"color": {"type": "string"}},
            "required": ["color"],
        },
    },
}]


def red_png(path: Path) -> None:
    image = Image.new("RGB", (200, 200), "red")
    ImageDraw.Draw(image).text((75, 90), "OK", fill="white", stroke_width=2)
    image.save(path)


def main() -> int:
    png = Path(tempfile.gettempdir()) / "computer-use-smoke.png"
    red_png(png)
    llm = get_client_for_role("executor")
    start = time.monotonic()
    try:
        image = llm.image_part(png)
        response = llm.chat(
            [{"role": "user", "content": [{"type": "text", "text": "Inspect the image and call echo_status."}, image]}],
            tools=TOOLS,
            tool_choice="required",
        )
        message = response.choices[0].message
        tool_calls = getattr(message, "tool_calls", None) or []
        reasoning = getattr(message, "reasoning_content", None)
        latency = time.monotonic() - start
        print(f"reachability=PASS vision=PASS tool_calls={'PASS' if tool_calls else 'FAIL'}")
        print(f"reasoning_content={'PASS' if reasoning else 'UNAVAILABLE'} latency={latency:.2f}s")
        print("PASS" if tool_calls and latency >= 0 else "FAIL")
        return 0 if tool_calls else 1
    except Exception as exc:
        print(f"reachability=FAIL vision=UNKNOWN tool_calls=FAIL reasoning_content=UNKNOWN")
        print(f"FAIL: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

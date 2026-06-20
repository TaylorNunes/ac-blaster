import base64
import json

def decode_broadlink(data: str):
    raw = base64.b64decode(data)

    # first 4 bytes are header length info in Broadlink format
    payload = raw[4:]

    # convert to hex bytes
    hex_view = payload.hex()

    # group for readability
    grouped = " ".join(hex_view[i:i+2] for i in range(0, len(hex_view), 2))

    return grouped


def decode_capture_file(filepath: str):
    with open(filepath, 'r') as f:
        data = json.load(f)

    codes = data.get('data', {})
    results = {}

    for category, commands in codes.items():
        results[category] = {}
        for command_name, base64_code in commands.items():
            results[category][command_name] = decode_broadlink(base64_code)

    return results


if __name__ == "__main__":
    results = decode_capture_file("capture.json")

    output_file = "capture_hex.json"
    with open(output_file, 'w') as f:
        json.dump(results, f, indent=2)

    print(f"Converted codes saved to {output_file}")

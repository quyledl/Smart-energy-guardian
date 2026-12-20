import serial
import json
import time

PORT = "COM14"

ser = serial.Serial(
    PORT,
    115200,
    timeout=0.5
)

time.sleep(2)

request_number = 0


def send_rpc(method, params):

    global request_number

    request_number += 1

    request_id = f"test-{request_number}"

    command = {
        "request_id": request_id,
        "method": method,
        "params": params
    }

    message = (
        "\nSEG_CMD,"
        + json.dumps(command)
        + "\n"
    )

    ser.reset_input_buffer()

    ser.write(message.encode("utf-8"))
    ser.flush()

    print("SEND:", command)

    deadline = time.monotonic() + 5

    while time.monotonic() < deadline:

        line = ser.readline().decode(
            "utf-8",
            errors="replace"
        ).strip()

        if line.startswith("SEG_ACK,"):

            try:
                ack = json.loads(line[8:])
            except ValueError:
                continue

            if ack.get("request_id") == request_id:
                print("ACK:", ack)
                return ack

    print("RPC TIMEOUT")

    return None


try:

    while True:

        print("\n===== BUZZER RPC TEST =====")
        print("1. Get MUTE state")
        print("2. Mute buzzer")
        print("3. Unmute buzzer")
        print("0. Exit")

        choice = input("Select: ")

        if choice == "1":
            send_rpc("getStateMUTE", None)

        elif choice == "2":
            send_rpc("setStateMUTE", True)

        elif choice == "3":
            send_rpc("setStateMUTE", False)

        elif choice == "0":
            break

        else:
            print("Invalid choice")

finally:
    ser.close()
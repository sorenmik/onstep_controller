# Onstep cmds:  https://onstep.groups.io/g/main/wiki/23755

import time
import gatt
import signal
import sys
import threading
import serial


VERBOSE = True

## CONTROLLER SETTINGS
CONTROLLER_MAC_ADDR = "2C:BA:BA:4F:2C:68"
CONTROLLER_KEEPALIVE_INTERVAL_S = 8

## ONSTEP SETTINGS
ONSTEP_PORT = "/dev/rfcomm0"
ONSTEP_BAUD = 115200
ONSTEP_DEFAULT_SPEED = 8


class OnstepController:
    
    def __init__(self) -> None:

        self.shutting_down = False

        self.ser = None
        self._connect()
        self._check_connection()

        # Start with default speed - we cannot read out the current speed, so force it to a known value
        self.speed = ONSTEP_DEFAULT_SPEED
        self._set_speed()
        
    def _connect(self, retry_interval_s: float = 2.0) -> None:
        print(f"- Connecting to Onstep controller on: {ONSTEP_PORT} @ {ONSTEP_BAUD} baud")

        while self.ser is None and not self.shutting_down:
            try:
                self.ser = serial.Serial(ONSTEP_PORT, ONSTEP_BAUD, timeout=0.5)
            except Exception as e:
                print(f"- Failed to connect to Onstep: {e}. Retrying...")
                time.sleep(retry_interval_s)

    def _check_connection(self, retry_interval_s: float = 2.0) -> None:
        ping_status = None
        
        while ping_status is None and not self.shutting_down:
            time.sleep(retry_interval_s)
            ping_status = self.ping()
            
            if ping_status is not None:
                print(f"- Connection established: {ping_status}")
            else:
                print("- Connection failed")

    def _send_cmd(self, cmd, wait_for_response: bool = False, timeout_s: float = 1.0) -> str:
        if self.shutting_down:
            return ""
        
        if self.ser is None:
            return ""

        # Flush any prior input to avoid mixing old responses
        try:
            self.ser.reset_input_buffer()
            self.ser.reset_output_buffer()
        except Exception:
            pass

        # Write command
        try:
            self.ser.write(cmd.encode())
        except Exception as e:
            print(f"- Serial write failed: {e}")
            self.ser = None
            if self.shutting_down:
                return ""
            else:
                self._connect()
                return ""

        # Listen for response if requested
        if not wait_for_response:
            return ""
        
        end_time = time.time() + timeout_s
        buf = bytearray()
        while time.time() < end_time:
            if self.ser is None or self.shutting_down:
                break
            try:
                if self.ser.in_waiting:
                    buf += self.ser.read(self.ser.in_waiting)
                    if b"#" in buf:
                        break
            except Exception:
                pass
            time.sleep(0.01)

        if not buf:
            return ""
        try:
            return buf.decode(errors='ignore')
        except Exception:
            return ""

    def ping(self) -> str:
        ping = self._send_cmd(":GVP#", wait_for_response=True).strip()
        if not ping:
            return None

        # Ensure we check the start of the response
        if ping.startswith("On-Step"):
            version = self._send_cmd(":GVN#", wait_for_response=True).strip()
            return f"{ping.replace('#', '')} - v{version.replace('#', '')}"

        return None

    def exit(self) -> None:
        # Stop all slewing
        self._send_cmd(":Q#")
        time.sleep(1.0)

        if self.ser is not None:
            try:
                self.ser.close()
            except Exception:
                pass
            self.ser = None

    def _set_speed(self) -> None:
        self._send_cmd(f":R{self.speed}#")

    def toggle_tracking(self) -> None:
        if hasattr(self, "tracking_enabled"):
            self.tracking_enabled = not self.tracking_enabled
        else:
            self.tracking_enabled = False

        if self.tracking_enabled:
            self._send_cmd(":Te#")
        else:
            self._send_cmd(":Td#")

    def increase_speed(self) -> None:
        self.speed = min(self.speed + 1, 9)
        self._set_speed()

    def decrease_speed(self) -> None:
        self.speed = max(self.speed - 1, 0)
        self._set_speed()

    def set_move_start(self, direction) -> None:
        MOVE_START = {
            "north": ":Mn#",
            "south": ":Ms#",
            "west":  ":Mw#",
            "east":  ":Me#",
        }

        if direction in MOVE_START:
            self._send_cmd(MOVE_START[direction])
        
    def set_move_stop(self, direction) -> None:
        MOVE_STOP = {
            "north": ":Qn#",
            "south": ":Qs#",
            "west":  ":Qw#",
            "east":  ":Qe#",
        }
        
        if direction in MOVE_STOP:
            self._send_cmd(MOVE_STOP[direction])

class GearVRDevice(gatt.Device):

    # Watch for state changes
    WATCHED_BUTTONS = (
        "TouchPadUp",
        "TouchPadDown",
        "TouchPadLeft",
        "TouchPadRight",
        "VolumeUp",
        "VolumeDown",
        "Home",
        "Trigger",
    )
    TOUCHPAD_DIRS = ("TouchPadUp", "TouchPadDown", "TouchPadLeft", "TouchPadRight")

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)

        self._lock = threading.Lock()
        self.controller = None

        self.movement_direction_swap = {
            "north_south": False,
            "east_west": False,
            "rotate_90": False
        }

        self.buttons = {
            "Idle": None,
            "Trigger": None,
            "Home": None,
            "Back": None,
            "Touchpad": None,
            "TouchPadUp": None,
            "TouchPadDown": None,
            "TouchPadLeft": None,
            "TouchPadRight": None,
            "VolumeUp": None,
            "VolumeDown": None,
            "PadX": None,
            "PadY": None,
        }

        # Initialize previous states for watched buttons to False
        self.prev_states = {k: False for k in self.WATCHED_BUTTONS}

        # Doubleclick tracking
        self.last_trigger_time = None

        # Reconnect tracking
        self.disconnect_counter = 0

        print(f"- Connecting to Gear VR device on: {self.mac_address}")

    def set_controller(self, controller) -> None:
        self.controller = controller

    def connect_succeeded(self) -> None:
        super().connect_succeeded()
        print(f"- Connected: {self.mac_address}")

    def connect_failed(self, error) -> None:
        super().connect_failed(error)
        self.disconnect_counter += 1
        
        self.schedule_reconnect()
        print(f"- Connection failed: {error}. Attempting reconnect #{self.disconnect_counter}")

    def disconnect_succeeded(self) -> None:
        super().disconnect_succeeded()
        self.disconnect_counter += 1

        self.schedule_reconnect()
        print(f"- Disconnected. Attempting reconnect #{self.disconnect_counter}")

    def schedule_reconnect(self, delay=5) -> None:
        if hasattr(self, "reconnect_scheduled") and self.reconnect_scheduled:
            return
        
        if getattr(self, "shutting_down", False):
            return

        self.reconnect_scheduled = True

        def reconnect():
            self.reconnect_scheduled = False
            if getattr(self, "shutting_down", False):
                return
            self.connect()

        threading.Timer(delay, reconnect).start()

    def services_resolved(self) -> None:
        super().services_resolved()

        # Vendor service
        vendor_service = next(
            s for s in self.services
            if s.uuid == "4f63756c-7573-2054-6872-65656d6f7465"
        )

        # Setup and data characteristics
        self.setup_char = next(
            c for c in vendor_service.characteristics
            if c.uuid == "c8c51726-81bc-483b-a052-f7a14ea3d282"
        )
        self.data_char = next(
            c for c in vendor_service.characteristics
            if c.uuid == "c8c51726-81bc-483b-a052-f7a14ea3d281"
        )

        # Send init sequence
        for cmd in [b"\x01\x00", b"\x06\x00", b"\x07\x00", b"\x08\x00"]:
            self.setup_char.write_value(cmd)

        # Subscribe to notifications
        self.data_char.enable_notifications()
        print("- Notifications enabled. Listening for controller input...")

        # Start periodic keepalive
        if not hasattr(self, "keepalive_thread_started"):
            self.keepalive_active = True
            threading.Thread(target=self.keepalive_loop, daemon=True).start()
            self.keepalive_thread_started = True

    def keepalive_loop(self) -> None:
        while self.keepalive_active and not getattr(self, "shutting_down", False):
            try:
                self.setup_char.write_value(b'\x04\x00')
            except Exception as e:
                if not getattr(self, "shutting_down", False):
                    print(f"- Keepalive failed: {e}")
            time.sleep(CONTROLLER_KEEPALIVE_INTERVAL_S)

    def characteristic_value_updated(self, characteristic, value) -> None:
        with self._lock:

            # Verify data
            if characteristic != self.data_char:
                return
            if len(value) < 59:
                return

            buttons = value[58]

            # Parse touchpad axes
            axisLim = 0.4
            rawX = (((value[54] & 0xF) << 6) + ((value[55] & 0xFC) >> 2)) & 0x3FF
            rawY = (((value[55] & 0x3) << 8) + value[56]) & 0x3FF

            if rawX == 0 and rawY == 0: # No touch
                axisX = None
                axisY = None

            else:
                centeredX = rawX - 150
                centeredY = rawY - 150

                axisX = max(-1.0, min(1.0, centeredX / 150.0))
                axisY = max(-1.0, min(1.0, centeredY / 150.0))

            # To dict
            self.buttons["Idle"]          = bool(buttons & 64) and axisX is None and axisY is None
            self.buttons["Trigger"]       = bool(buttons & 1)
            self.buttons["Home"]          = bool(buttons & 2)
            self.buttons["Back"]          = bool(buttons & 4)
            self.buttons["Touchpad"]      = bool(buttons & 8)
            self.buttons["TouchPadUp"]    = bool(buttons & 8) and axisY is not None and axisY < -axisLim
            self.buttons["TouchPadDown"]  = bool(buttons & 8) and axisY is not None and axisY > axisLim
            self.buttons["TouchPadLeft"]  = bool(buttons & 8) and axisX is not None and axisX < -axisLim
            self.buttons["TouchPadRight"] = bool(buttons & 8) and axisX is not None and axisX > axisLim
            self.buttons["VolumeUp"]      = bool(buttons & 16)
            self.buttons["VolumeDown"]    = bool(buttons & 32)
            self.buttons["PadX"]          = axisX
            self.buttons["PadY"]          = axisY
            
        # Outside lock
        self.handle_state_changes()

    def get_movement_directions(self) -> dict:
        if self.movement_direction_swap["rotate_90"]:
            return {
                "TouchPadLeft":  "north" if not self.movement_direction_swap["north_south"] else "south",
                "TouchPadRight": "south" if not self.movement_direction_swap["north_south"] else "north",
                "TouchPadUp":    "east"  if not self.movement_direction_swap["east_west"]   else "west",
                "TouchPadDown":  "west"  if not self.movement_direction_swap["east_west"]   else "east"
            }
        
        return {
            "TouchPadUp":    "north" if not self.movement_direction_swap["north_south"] else "south",
            "TouchPadDown":  "south" if not self.movement_direction_swap["north_south"] else "north",
            "TouchPadLeft":  "west"  if not self.movement_direction_swap["east_west"]   else "east",
            "TouchPadRight": "east"  if not self.movement_direction_swap["east_west"]   else "west"
        }

    def handle_state_changes(self) -> None:
        if self.controller is None:
            return

        # Compute edges for watched buttons
        edges: dict[str, bool] = {}

        for btn in self.WATCHED_BUTTONS:
            cur = bool(self.buttons.get(btn, False))
            prev = self.prev_states[btn]

            if cur != prev:
                self.prev_states[btn] = cur
                edges[btn] = cur  # True = rising, False = falling


        # Get current movement directions based on state
        directions = self.get_movement_directions()

        ### Handle direction-swapping: on [Trigger] press
        if edges.get("Trigger"):
            self.handle_axis_rotation()
            self.handle_axis_mirroring(directions)

        ### Handle directions: on [TouchPad] press/release
        for btn, direction in directions.items():
            if btn not in edges:
                continue

            if edges[btn]:
                self.controller.set_move_start(direction)
                verbose_print(f"--> Go {direction}")
            else:
                self.controller.set_move_stop(direction)
                verbose_print(f"--> Stop {direction}")


        ### Handle speeds: on [VolumeUp]/[VolumeDown] press
        if edges.get("VolumeUp"):
            self.controller.increase_speed()
            verbose_print(f"--> increase_speed")

        if edges.get("VolumeDown"):
            self.controller.decrease_speed()
            verbose_print(f"--> decrease_speed")


        ### Handle tracking toggle: on [Home] press
        if edges.get("Home"):
            verbose_print(f"--> toggle_tracking")
            self.controller.toggle_tracking()

    def handle_axis_rotation(self) -> None:
        # Only allow if not moving
        if not any(self.buttons.get(btn, False) for btn in self.TOUCHPAD_DIRS):

            # Detect double-click
            now = time.time()
            is_double_click = (
                self.last_trigger_time is not None and
                now - self.last_trigger_time < 0.5
            )

            if is_double_click:
                self.movement_direction_swap["rotate_90"] ^= True
                verbose_print(f"--> Rotating directions: {self.movement_direction_swap['rotate_90']}")
                self.last_trigger_time = None
            else:
                self.last_trigger_time = now

    def handle_axis_mirroring(self, directions) -> None:

        active_directions = {
            directions[btn]
            for btn, pressed in self.buttons.items()
            if pressed and btn in directions
        }

        if "east" in active_directions or "west" in active_directions:
            self.movement_direction_swap["east_west"] ^= True
            verbose_print(f"--> Mirror east-west: {self.movement_direction_swap['east_west']}")

        if "north" in active_directions or "south" in active_directions:
            self.movement_direction_swap["north_south"] ^= True
            verbose_print(f"--> Mirror north-south: {self.movement_direction_swap['north_south']}")



def verbose_print(msg) -> None:
    if VERBOSE:
        print(msg)

shutting_down = False
def shutdown(signum, frame):
    global shutting_down

    if shutting_down:
        return
    shutting_down = True


    print("Exiting...")

    gear_vr_device.shutting_down = True
    gear_vr_device.keepalive_active = False

    try:
        gear_vr_device.disconnect()
    except Exception:
        pass

    onstep_controller.shutting_down = True
    onstep_controller.exit()

    gatt_manager.stop()

    sys.exit(0)



if __name__ == "__main__":

    print("\n=== Starting Onstep controller ===")
    onstep_controller = OnstepController()

    print("\n=== Starting Gear VR controller ===")
    gatt_manager = gatt.DeviceManager(adapter_name='hci0')
    gear_vr_device = GearVRDevice(mac_address=CONTROLLER_MAC_ADDR, manager=gatt_manager)
    gear_vr_device.set_controller(onstep_controller)
    gear_vr_device.connect()

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    gatt_manager.run()
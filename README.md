# onstep_controller

Control an OnStep telescope mount using a Samsung Gear VR controller over Bluetooth Low Energy (BLE).

This project translates VR controller inputs into OnStep serial commands for real-time telescope movement control.


## Features

### Movement control
- Touchpad controls mount slewing (north, south, east, west)

### Direction control
- Trigger + Touchpad: mirror movement axes
- Double-click Trigger: rotate movement orientation by 90° (swap axes)

### Speed control
- Volume Up: increase slew speed
- Volume Down: decrease slew speed

### Tracking control
- Home button: toggle tracking on/off


## Setup

1) **Satisfy dependencies**: ```pip install pyserial gatt```

2) **Setup devices**: Edit configuration in ```src/main.py``` and ```src/first_time_setup.sh```

3) **Pair devices**: Run ```src/first_time_connect.sh```

4) **Run program**: ```./run.sh```


## TODO

- Add support for focuser control

- Add config file for hardcoded vals
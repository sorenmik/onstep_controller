#!/bin/bash

ONSTEP_ADDR="30:C6:F7:91:84:6A"
CONTROLLER_ADDR="2C:BA:BA:4F:2C:68"



######### Onstep
bluetoothctl << EOF >/dev/null
power on
agent on
default-agent
connect $ONSTEP_ADDR
quit
EOF


######### Samsung Gear VR controller
bluetoothctl << EOF >/dev/null
remove $CONTROLLER_ADDR
scan on
pair $CONTROLLER_ADDR
trust $CONTROLLER_ADDR
connect $CONTROLLER_ADDR
quit
EOF

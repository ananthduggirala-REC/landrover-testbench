# landrover-testbench
Landrover testbench setup plan with html visualization, sensors and controllers
# Autonomous Intelligent Rover — Embedded Control, AI Vision and Safety System

An experimental autonomous ground vehicle integrating NVIDIA Jetson edge AI, distributed ESP32 controllers, RGB-D perception, motor control, electrical protection, real-time telemetry and hardware-in-the-loop testing.

The project follows a modular development approach in which the individual electronic subsystems are validated on an open laboratory test bench before integration with the mechanical rover chassis.

## 1. Project Objectives

- Develop an intelligent four-wheel robotic platform.
- Implement offline object detection using YOLO26.
- Integrate Intel RealSense D435i RGB-D perception.
- Develop distributed control using three ESP32 microcontrollers.
- Implement independent motor control and current monitoring.
- Establish manual, assisted and autonomous operating modes.
- Implement hardware and software safety mechanisms.
- Develop a real-time monitoring and control dashboard.
- Generate experimental datasets for future research publications.
- Validate all electronic subsystems before mechanical integration.

## 2. Current Development Status

| Subsystem | Status |
|---|---|
| NVIDIA Jetson | Tested |
| Intel RealSense D435i | Tested |
| GitHub integration | Tested |
| YOLO26 offline inference | Tested |
| Dashboard simulation | Passed |
| Automated simulation tests | 8/8 passed |
| Automated bench sequence — simulation | 17/17 passed |
| ESP32 firmware compilation | Pending verification |
| Motor interface board | Awaiting integration |
| Current-sensing system | Pending hardware testing |
| Laboratory load testing | Pending |
| Main motor integration | Pending |
| Autonomous navigation | Future development |

Simulation results do not constitute hardware validation.

## 3. System Architecture

```mermaid
flowchart TD
    CAM[Intel RealSense D435i] --> J[NVIDIA Jetson]
    GPS[USB GPS] --> J
    J --> AI[YOLO26 Vision and Depth]
    J <--> DASH[Offline Web Dashboard]
    J <--> E1[ESP32 1 Motor Node]
    J <--> E2[ESP32 2 Sensor Node]
    J <--> E3[ESP32 3 Power Node]
    RC[Radio Receiver] --> E1
    E1 --> BUF[Logic Interface Board]
    BUF --> DRV[Motor Drivers]
    DRV --> M[Four Drive Channels]
    US[Ultrasonic Sensors] --> E2
    IMU[BNO085 IMU] --> E2
    INA[INA226] --> E2
    DRV --> E3
    E3 --> SAFE[Safety Chain]
    ESTOP[Emergency Stop] --> SAFE
    SAFE --> DRV
```

## 4. Hardware Configuration

### 4.1 Edge Computing and Perception

- NVIDIA Jetson processor
- Intel RealSense D435i depth camera
- YOLO26 object detection model
- USB GPS receiver
- Local data storage
- Offline web-based monitoring dashboard

### 4.2 Distributed Embedded Controllers

| Controller | Responsibility |
|---|---|
| ESP32 #1 | Motor control, PWM, radio input and operating modes |
| ESP32 #2 | Environmental sensors, IMU, battery monitoring and STOP signal |
| ESP32 #3 | Motor current monitoring and protection |

### 4.3 Motor and Electrical Hardware

- Four drive channels: FL, FR, RL and RR
- BTS7960 motor driver modules
- Mega Torque 250 W, 18 V DC planetary geared encoder motors
- 74HCT245 logic buffer
- SN74LVC245AN logic buffer
- INA226 current and voltage monitoring
- Emergency stop switch
- Main and branch protection fuses
- Positive and negative distribution busbars
- DIN rail terminal blocks
- DC-DC converters
- Aluminium extrusion chassis
- Cooling fans and electrical mounting plates

## 5. Repository Structure

```text
rover/
├── README.md
├── firmware/
│   ├── blink_test/
│   │   └── blink_test.ino
│   ├── motor_node/
│   │   └── motor_node.ino
│   ├── sensor_node/
│   │   └── sensor_node.ino
│   └── power_node/
│       └── power_node.ino
├── jetson/
│   ├── setup_jetson.sh
│   ├── bench_server.py
│   ├── vision_node.py
│   └── tools/
│       ├── serial_probe.py
│       ├── log_to_csv.py
│       └── bench_sequence.py
├── dashboard/
│   └── index.html
├── docs/
│   ├── BENCH_PLAN.md
│   ├── PROTOCOL.md
│   └── GITHUB_HF.md
└── .github/
    └── workflows/
```

The directory structure above is the intended repository organisation. File locations should be checked against the actual repository.

## 6. Getting Started

### 6.1 Jetson Installation

Clone the repository and enter its root directory.

```bash
git clone <repository-url>
cd <repository-directory>
```

Install the required Jetson dependencies:

```bash
cd jetson
chmod +x setup_jetson.sh
./setup_jetson.sh
```

### 6.2 Run Without Hardware

```bash
python3 bench_server.py --sim
```

Open the dashboard from a computer connected to the same local network:

```text
http://<jetson-ip>:8080
```

The Jetson IP address can be obtained using:

```bash
hostname -I
```

Simulation mode does not require ESP32 boards, motor drivers, sensors or motors.

### 6.3 Hardware Mode

After completing the initial electrical safety checks:

```bash
python3 bench_server.py
```

The server is designed to identify the ESP32 nodes and GPS receiver automatically, independent of their USB connection order.

## 7. ESP32 Firmware

The firmware targets Arduino-ESP32 Core 3.x.

### 7.1 Blink Test

`firmware/blink_test/blink_test.ino`

Initial board-level validation firmware.

Functions:

- Four LED output tests
- Sequential LED patterns
- PWM output verification
- Fan duty-cycle testing

PWM sequence:

```text
0% → 30% → 60% → 100% → 0%
```

This sketch must be tested on every ESP32 before loading its application firmware.

### 7.2 Motor Node

`firmware/motor_node/motor_node.ino`

Responsibilities:

- Four independent motor channels
- PWM generation
- Direction control
- Radio receiver input
- Motor arming and disarming
- Operating mode selection
- Acceleration ramp limiting
- Stall detection rule
- Host heartbeat monitoring
- Emergency stop response

The firmware must start in a safe, disarmed condition.

### 7.3 Sensor Node

`firmware/sensor_node/sensor_node.ino`

Responsibilities:

- Ultrasonic distance measurements
- INA226 voltage and current monitoring
- BNO085 IMU acquisition
- STOP signal monitoring
- Sensor telemetry transmission

The INA226 implementation does not require an additional sensor library.

The BNO085 functionality remains disabled until its wiring and communication have been validated.

### 7.4 Power Node

`firmware/power_node/power_node.ino`

Responsibilities:

- Motor driver current-sense acquisition
- Individual channel current monitoring
- Peak current protection
- Continuous current protection
- Total current protection
- Fault reporting
- Safety shutdown request

The initial implementation follows current-sensing Option B from Manual Section 5.15.

Current-sense scaling, ADC protection and trip thresholds must be experimentally validated before connecting the main motors.

## 8. Logic-Level Interface Board

The interface board separates the ESP32 control signals from the motor driver logic interfaces.

| IC | Supply | Proposed application |
|---|---|---|
| 74HCT245 / 74HCT245D | 5 V | ESP32 3.3 V to 5 V control signals |
| SN74LVC245AN | 3.3 V | Compatible 5 V logic inputs to 3.3 V outputs |

### Interface Requirements

- Common logic ground where non-isolated interfaces are used.
- 100 nF decoupling capacitor near each IC supply.
- Defined DIR and OE control states.
- Safe default motor enable states.
- No floating motor control inputs.
- Verify output voltage using a multimeter and oscilloscope.
- Verify PWM frequency and duty cycle.
- Verify emergency stop and reset behaviour.
- Keep high-current motor wiring separated from signal wiring.

The SN74LVC245AN must not be powered from 5 V. Confirm the exact manufacturer's datasheet and input-voltage limits.

Direct 3.3 V operation of BTS7960 modules must not be assumed reliable, even with laboratory fans, because module input circuitry may vary.

## 9. Jetson Software Modules

### 9.1 Bench Server

`bench_server.py`

- Automatic serial device discovery
- ESP32 communication
- GPS acquisition
- Command routing
- Real-time telemetry
- Data logging
- Dashboard hosting
- Simulation support

### 9.2 Vision Node

`vision_node.py`

- YOLO26 offline inference
- Intel RealSense D435i image acquisition
- Object classification
- Bounding-box generation
- Depth association for detected objects
- Vision telemetry

Object detection and depth estimation are the foundation for future autonomous navigation algorithms.

### 9.3 Diagnostic Tools

| Tool | Function |
|---|---|
| `serial_probe.py` | Identify and inspect serial data |
| `log_to_csv.py` | Convert recorded logs into CSV datasets |
| `bench_sequence.py` | Execute automated bench tests and generate reports |

## 10. Web Dashboard

The dashboard is designed as a standalone HTML interface that operates without an internet connection.

Features:

- ESP32 node connection status
- Safety-chain status
- Operating mode selection
- ARM and DISARM controls
- Individual motor duty-cycle sliders
- Forward and reverse tests
- PWM sweep tests
- Individual motor currents
- Total system current
- Battery voltage
- Ultrasonic measurements
- IMU measurements
- GPS information
- Radio receiver channels
- YOLO26 detection results
- Rolling 30-second telemetry charts
- STOP ALL command
- Space-bar emergency software stop

The dashboard STOP command supplements, but does not replace, an independent hardware emergency stop.

## 11. Laboratory Test Bench

The initial laboratory tests use low-power substitute loads instead of the four main rover motors.

| Channel | Laboratory load | Test objective |
|---|---|---|
| FL | 12 V fan | PWM and enable control |
| FR | Small BLDC motor with encoder and compatible driver | Speed and encoder feedback |
| RL | Second fan or suitable lamp | Independent channel control |
| RR | LED pair with current-limiting resistors | Forward and reverse indication |

### Bench Power Supply

- Nominal load supply: 12 V DC
- Initial current limit: 3 A maximum
- Separate regulated logic supplies as required
- Jetson powered using its appropriate rated supply
- Individual branch protection
- Emergency power isolation

The 3 A limit applies to the initial low-power load circuit, not necessarily the Jetson supply.

Ordinary brushless cooling fans must not be reverse-driven using an H-bridge unless explicitly supported by the fan manufacturer.

## 12. Laboratory Validation Procedure

The detailed test procedure is maintained in `docs/BENCH_PLAN.md`.

The following is the proposed high-level validation sequence. The exact T0–T12 identifiers and acceptance criteria must be reconciled with the bench plan.

| Test | Validation |
|---|---|
| T0 | Visual inspection and continuity |
| T1 | Regulated power supply verification |
| T2 | ESP32 blink test |
| T3 | USB serial communication |
| T4 | Logic buffer and PWM verification |
| T5 | Individual load control |
| T6 | Direction and ramp testing |
| T7 | Current-sensor calibration |
| T8 | Ultrasonic sensor validation |
| T9 | IMU and GPS validation |
| T10 | Radio control and operating modes |
| T11 | Heartbeat failure and emergency stop |
| T12 | Integrated system validation |

### Test Execution Algorithm

```text
START
  Disconnect all main motors
  Inspect wiring and polarity
  Check continuity and short circuits
  Set laboratory supply current limit
  Verify regulated supply voltages
  Test each ESP32 independently
  Verify logic interface signals
  Establish Jetson communication
  Connect one low-power load
  Verify PWM and safe shutdown
  Repeat for remaining channels
  Validate sensors and current monitoring
  Execute fault-injection tests
  Record telemetry and pass/fail results
  Approve or reject motor integration
END
```

## 13. BLDC Encoder Configuration

Configure the encoder resolution for the FR test channel using:

```text
CFG cpr 2 <n>
```

Replace `<n>` with the correct encoder resolution expected by the firmware.

Verify:

- Pulses per revolution
- Quadrature decoding multiplier
- Encoder voltage compatibility
- Driver PWM requirements
- Direction control
- Enable and brake requirements
- Maximum permissible speed

Modify the FR channel configuration in `motor_node.ino` if the BLDC driver requires additional control signals.

## 14. Safety Architecture

The rover incorporates multiple levels of protection.

| Protection level | Mechanism |
|---|---|
| Electrical | Main fuse and branch fuses |
| Hardware | Independent emergency stop and driver inhibition |
| Power monitoring | Peak, continuous and total current limits |
| Embedded control | Stall detection and acceleration limiting |
| Communication | Host heartbeat timeout |
| Operator control | ARM, DISARM and STOP commands |
| Autonomous control | Proposed obstacle detection and motion inhibition |

A communication failure, controller reset or critical fault must transition the rover into a safe state.

Emergency stop operation must not depend exclusively on the Jetson, USB communication, dashboard or ESP32 software.

## 15. Transition to Main Rover Motors

The main motors must remain disconnected until the laboratory tests are completed.

Integration sequence:

1. Complete all applicable bench tests.
2. Validate the 74HCT245 and SN74LVC245AN interface circuits.
3. Verify motor driver voltage, current and thermal ratings.
4. Verify battery voltage and maximum charging voltage.
5. Verify cable sizes, busbars and fuse coordination.
6. Validate the hardware emergency stop.
7. Mount and secure the motors mechanically.
8. Lift and secure the rover so the wheels are clear of the ground.
9. Connect one motor with appropriate current protection.
10. Begin with a low duty cycle.
11. Validate direction, encoder feedback and current.
12. Repeat for the remaining motors.
13. Perform coordinated four-wheel testing.
14. Perform controlled low-speed ground trials.

Do not assume that the advertised BTS7960 module peak-current rating is its continuous operating capability.

## 16. Data Logging and Research Datasets

The project is intended to generate experimental datasets for performance evaluation and research publications.

Proposed recorded parameters:

- Timestamp
- Motor channel
- Commanded PWM duty cycle
- Motor direction
- Encoder speed
- Individual motor current
- Total current
- Battery voltage
- Ultrasonic distances
- IMU acceleration
- IMU angular velocity
- GPS position
- Object class
- Detection confidence
- Object depth
- Operating mode
- Communication latency
- Fault code
- Emergency stop status

### Proposed Research Experiments

- PWM versus motor speed
- Motor speed versus current consumption
- Acceleration ramp performance
- Motor stall detection
- Current protection response
- Emergency stop response time
- Communication failure recovery
- Object detection accuracy
- RGB-D distance estimation accuracy
- Edge AI inference latency
- Energy consumption under different operating conditions
- Manual versus autonomous operation

These experiments will support future conference and journal publications.

## 17. GitHub and Hugging Face Integration

### GitHub

Maintain:

- ESP32 firmware
- Jetson Python applications
- Dashboard source code
- Wiring diagrams
- Pin mapping tables
- Electrical and mechanical documentation
- Test procedures
- Configuration templates
- Automated test scripts
- Small example datasets
- Continuous integration workflows

### Hugging Face

Maintain, subject to licensing and privacy requirements:

- YOLO26 model weights
- Trained model checkpoints
- Large experimental datasets
- Selected RGB-D recordings
- Anonymised telemetry logs
- Model cards
- Dataset cards
- Research evaluation results

Refer to `docs/GITHUB_HF.md` for synchronisation instructions.

Do not commit access tokens, passwords, private credentials or unrestricted personal location data.

## 18. Continuous Integration

GitHub Actions is intended to compile all four ESP32 sketches on repository pushes.

The CI workflow should validate:

- Arduino-ESP32 compilation
- Required firmware dependencies
- Python syntax
- Automated simulation tests
- Serial protocol consistency
- Configuration integrity

A successful CI build verifies software build compatibility but does not establish electrical or mechanical safety.

## 19. Validation Results

| Validation | Reported result |
|---|---|
| Automated simulation tests | 8/8 passed |
| Scripted bench simulation | 17/17 passed |
| Dashboard simulation | No reported errors |
| YOLO26 offline inference | Tested |
| RealSense D435i integration | Tested |
| Firmware compilation | Pending |
| ESP32 hardware validation | Pending |
| Main motor validation | Pending |

## 20. Pending Engineering Decisions

- Final selection of current-sensing Option A, B or C.
- Calibration of BTS7960 current-sense outputs.
- Final BLDC encoder configuration.
- Logic interface board validation.
- Final motor driver continuous-current suitability.
- Hardware emergency stop implementation.
- Battery and fuse coordination.
- Final mechanical and electrical integration.
- Autonomous navigation algorithm development.

## 21. Development Roadmap

| Phase | Activity | Status |
|---|---|---|
| 1 | Jetson and RGB-D perception | Completed initial testing |
| 2 | Offline YOLO26 inference | Completed initial testing |
| 3 | Firmware and dashboard simulation | Completed initial testing |
| 4 | ESP32 and logic interface validation | Next |
| 5 | Low-power laboratory load testing | Planned |
| 6 | Sensor and protection calibration | Planned |
| 7 | Main motor testing | Planned |
| 8 | Mechanical integration | Planned |
| 9 | Manual rover operation | Planned |
| 10 | Assisted and autonomous navigation | Planned |
| 11 | Experimental dataset generation | Planned |
| 12 | Research publication | Planned |

## 22. Documentation

- `docs/BENCH_PLAN.md` — Laboratory setup, wiring, components and validation procedures.
- `docs/PROTOCOL.md` — Serial communication and server commands.
- `docs/GITHUB_HF.md` — Repository, model and dataset management.
- Manual v4.0 — Reference pin maps and system integration.
- Manual Section 5.15 — Current-sensing architecture.

## 23. License and Research Use

The repository license is to be selected by the project owner.

Third-party software, model weights, datasets and hardware documentation remain subject to their respective licenses.

This platform is an experimental research and educational system. Hardware must be operated under appropriate laboratory supervision until electrical, mechanical and functional safety validation is complete.

---

**Project status:** Active development — electronic test bench and hardware validation stage.

**Development platform:** NVIDIA Jetson + ESP32 + Intel RealSense D435i + YOLO26.

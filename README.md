# Bus Charging Scheduler

## Overview
Bus Charging Scheduler is a Python + Streamlit application that schedules charging operations for electric buses traveling between Bengaluru and Kochi.

## Screenshots

### Scenario Selection
![1](images/1.png)

### Scenario Input View
![2](images/2.png)

### Bus Timetable
![3](images/3.png)

### Station Charging Schedule
![4](images/4.png)

### Scheduler Output
![5](images/5.png)


The system:
- Loads scenario data from configurable files
- Generates charging plans for buses
- Prevents battery range violations
- Manages charger contention at stations
- Displays bus timelines and station schedules

## Problem Statement

Route:

Bengaluru → A → B → C → D → Kochi

### Constraints
- Battery Range: 240 km
- Charging Time: 25 minutes
- One charger per station
- No bus can travel more than 240 km without recharging

## Features

- Scenario selection using Streamlit dropdown
- Charging plan generation
- Per-bus timetable
- Per-station charging order view
- Configurable optimization weights
- Scalable architecture for future rules and stations

## Project Structure

```text
project/
│
├── app.py
├── scheduler/
├── scenarios/
├── README.md
├── ARCHITECTURE.md
├── requirements.txt
│
├── images/
│   ├── 1.png
│   ├── 2.png
│   ├── 3.png
│   ├── 4.png
│   └── 5.png
```



## Installation

```bash
git clone <repository-url>
cd bus-charging-scheduler
pip install -r requirements.txt
```

## Run Application

```bash
streamlit run app.py
```

## Configuration

Weights can be modified in scenario files:

```json
{
  "weights": {
    "individual": 1.0,
    "operator": 1.0,
    "overall": 1.0
  }
}
```

## Scenarios

The application includes:

1. Even Spacing
2. Bunched Start
3. Asymmetric Load
4. Operator Heavy
5. Worst Case Convergence

## Deliverables

- Streamlit Application
- Scheduler Engine
- Scenario Files
- README.md
- ARCHITECTURE.md

## License

Educational / Assessment Project

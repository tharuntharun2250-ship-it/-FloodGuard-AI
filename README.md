# FloodGuard AI

Full-stack flood monitoring and machine learning research platform
focused on Tamil Nadu, India.

## Live Website

[Launch FloodGuard AI](https://floodguard-ai-m75y.onrender.com)

## Features

- Secure user registration and login
- Interactive flood monitoring map
- Weather monitoring and rainfall analytics
- Satellite imagery using NOAA VIIRS and MODIS
- NASA GPM IMERG rainfall observations
- Location-based flood monitoring across 13 cities
- Sentinel-1 radar change analysis
- Official NDMA SACHET disaster alerts
- Copernicus GloFAS river discharge forecasts
- Random Forest model research and evaluation
- Saved analysis history

## Technology Stack

| Component | Technology |
|---|---|
| Frontend | React, Vite, JavaScript, CSS |
| Backend | Python, REST APIs |
| Database | MongoDB Atlas |
| Authentication | JWT and password hashing |
| Machine Learning | Random Forest |
| Maps | Leaflet, OpenStreetMap |
| Visualization | Recharts |
| Deployment | Docker, Render |
| CI/CD | GitHub Actions |

## Data Sources

- NASA GIBS
- NASA GPM IMERG
- NOAA VIIRS
- Open-Meteo
- Sentinel-1 and ASF DAAC
- Copernicus GloFAS
- Google Earth Engine (research)
- NDMA SACHET

## Machine Learning Research

- Historical samples: 6,599
- Flood events: 10
- Spatial blocks: 340
- Combined holdout accuracy: 81.12%

A small recent exploratory evaluation detected 0 of 6 flooded
candidates. Live AI predictions remain disabled pending validation.

FloodGuard AI is a research prototype, not a validated operational
flood warning system.

## Local Installation

Create the Python environment:

    py -m venv .venv
    .venv/Scripts/python.exe -m pip install -r backend/requirements.txt

Configure backend environment variables using backend/.env.example.

Start the backend:

    .venv/Scripts/python.exe backend/run_local.py

Open another terminal:

    cd client
    npm ci
    npm run dev

Open http://localhost:5173.

Some research features require additional dependencies, credentials
and private model artifacts.

## Data Privacy and Licensing

Private credentials, database records, training datasets and model
artifacts are excluded from this repository.

See [DATA_LICENSES.md](DATA_LICENSES.md) for licensing details.

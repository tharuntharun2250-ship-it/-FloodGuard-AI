# FloodGuard AI

A full-stack flood monitoring and machine learning research prototype
focused on Tamil Nadu, India.

## Features

- Interactive geographical monitoring map
- Current weather and rainfall analytics
- Satellite imagery using NOAA VIIRS, MODIS and NASA IMERG
- City-based flood monitoring
- Official NDMA SACHET disaster alerts
- Copernicus GloFAS river discharge forecasts
- Random Forest research and evaluation interface
- User authentication and saved analysis history
- MongoDB-supported user storage

## Technology Stack

- React, Vite, JavaScript and CSS
- Python backend and REST APIs
- MongoDB
- Leaflet, OpenStreetMap and Recharts
- Random Forest machine learning

## Data Sources

NASA GIBS, NASA GPM IMERG, Open-Meteo, Copernicus GloFAS,
Google Earth Engine, Sentinel-1, ASF DAAC and NDMA SACHET.

## Running Locally on Windows

Create a Python virtual environment:

    py -m venv .venv
    .venv/Scripts/python.exe -m pip install -r backend/requirements.txt

External data services and MongoDB may require configuration
using the provided .env.example files.

Start the backend:

    .venv/Scripts/python.exe backend/run_local.py

Open another terminal:

    cd client
    npm install
    npm run dev

Open http://localhost:5173.

Additional research and raster-processing dependencies are documented
in the backend requirements files.

## Machine Learning Research

The private research model was evaluated using 6,599 historical samples
across 10 flood events and 340 spatial blocks.

Historical combined holdout accuracy was 81.12%.
However, a small recent exploratory evaluation detected none of six
flooded candidates.

Live AI risk predictions are disabled pending appropriate scientific
validation. This application is not an operational flood warning system.

## Data and Privacy

Private training datasets, trained model artifacts, evaluation files,
database records and credentials are not distributed in this repository.

Some research features require privately configured data services
and research artifacts. Missing information is reported as unavailable.

Refer to DATA_LICENSES.md for source-specific licensing considerations.

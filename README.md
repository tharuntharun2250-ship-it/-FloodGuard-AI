# FloodGuard AI – Flood Monitoring and Machine Learning Research

FloodGuard AI is a full-stack flood monitoring and geospatial research application focused on Tamil Nadu, India. It brings together weather forecasts, satellite rainfall observations, radar research, river discharge forecasts and official disaster alerts in a responsive dashboard.

The project supports evidence-based monitoring and explores how machine learning could contribute to future flood-risk assessment. It is a research prototype, not an operational flood warning system.

## 🌐 Live Demo

- **Live Application:** https://floodguard-ai-m75y.onrender.com
- **GitHub Repository:** https://github.com/tharuntharun2250-ship-it/-FloodGuard-AI

> The free hosted service may take a little time to start after inactivity. Create an account or sign in to open the dashboard.

## ✨ Features

### User Authentication

- User registration and login
- JWT-based authentication
- Salted password hashing using scrypt
- Dashboard access after authentication
- Session restoration after page refresh
- Account-specific saved analysis history
- Sign out and persistent MongoDB-backed account storage

### Interactive Dashboard

- Current modeled temperature, rainfall, humidity and wind speed
- Short-term weather forecast and overview
- Location selection for 13 supported Tamil Nadu cities
- Interactive geographical view and quick menu navigation
- Data-source and model-readiness information

### Flood Map

- Interactive Leaflet map with OpenStreetMap basemap
- Monitoring location markers and selected-city view
- Support for experimental radar change-candidate overlays when validated processing results are available
- Map legends and clear interpretation guidance

### Weather and Rainfall Analytics

- Current weather and precipitation forecasts from Open-Meteo
- NASA GPM IMERG satellite rainfall estimates, including recent observations
- Daily rainfall accumulation and seven-day comparison
- District and city reference-point analysis
- Separate comparison between satellite rainfall estimates and weather-model output
- CSV data export and downloadable rainfall analysis reports

### Satellite Imagery

- Date-stamped NASA Global Imagery Browse Services (GIBS) imagery
- VIIRS true-color imagery from NOAA-20 and NOAA-21
- MODIS Terra true-color and cloud fraction imagery
- GPM IMERG precipitation-rate imagery
- Observation date selection, map zoom and opacity controls
- Layer descriptions, color legends and interpretation guidance

### Flood Detection

- Location-based monitoring for the selected city
- Current rainfall and available 24-hour, 72-hour and seven-day rainfall information
- Relevant official flood-related alert records from NDMA SACHET
- Clear indicators when flood status cannot be verified
- Sentinel-1 radar research modules for comparing compatible observations and identifying experimental land-to-low-backscatter changes

Rainfall, radar change candidates and the absence of official alert records do not independently establish whether a location is flooded or safe.

### AI Risk Assessment and Research

- Random Forest model evaluation and research-readiness information
- Five research inputs: 24-hour rainfall, 72-hour rainfall, elevation, terrain slope and drainage density proxy
- Historical training and holdout validation summaries
- Recent-event evaluation and model limitations
- Official disaster alert panel and Copernicus GloFAS seven-day river discharge outlook
- Clear unavailable-data states instead of fabricated predictions

### Analysis History

- User-specific workspace and saved analysis records
- Access to previously saved analysis information
- Account-based data persistence

## 🛠️ Technologies Used

| Technology | Purpose |
| --- | --- |
| React.js | Frontend development |
| Vite | Frontend build tool |
| CSS3 | Responsive user interface |
| Lucide React | Icons |
| Axios | HTTP requests |
| Python | Backend runtime and data processing |
| Python HTTP server | REST API development |
| MongoDB Atlas | Persistent account and analysis storage |
| PyMongo | MongoDB database integration |
| SQLite | Optional local account storage |
| JWT (HS256) | User authentication |
| scrypt | Password hashing |
| Leaflet / React Leaflet | Interactive maps |
| OpenStreetMap | Geographical basemap |
| Recharts | Charts and data visualization |
| Random Forest | Machine learning research |
| Rasterio, NumPy and SciPy | Radar raster-processing research |
| Docker | Containerized application deployment |
| Git & GitHub | Version control and source hosting |
| GitHub Actions | Automated testing and builds |
| Render | Full-stack cloud deployment |

## 🛰️ Data Sources

| Source | Purpose |
| --- | --- |
| [Open-Meteo](https://open-meteo.com/) | Modeled weather and precipitation forecasts |
| [NASA GIBS](https://www.earthdata.nasa.gov/data/tools/gibs) | Date-stamped satellite imagery |
| [NASA GPM IMERG](https://gpm.nasa.gov/data/imerg) | Satellite rainfall estimates |
| NOAA VIIRS and MODIS Terra | True-color satellite imagery and cloud observation products |
| [NASA OPERA / ASF DAAC](https://asf.alaska.edu/) | Sentinel-1 RTC radar acquisition and research data |
| Copernicus GloFAS via Open-Meteo | Modeled river discharge outlook |
| [NDMA SACHET](https://sachet.ndma.gov.in/) | Official disaster alert records |
| [Google Earth Engine](https://earthengine.google.com/) | Terrain and geospatial research inputs, where configured |
| [OpenStreetMap](https://www.openstreetmap.org/) | Map basemap and geographical context |

Third-party data may be delayed, incomplete or unavailable. Refer to [DATA_LICENSES.md](DATA_LICENSES.md) for source-specific licensing and usage conditions.

## 🏗️ System Architecture

```text
                    User
                      |
          React + Vite application
                      |
              Python REST API
            /         |         \
           /          |          \
    MongoDB Atlas   Weather &    Geospatial /
    accounts and    alert APIs   satellite data
    saved records
```

The frontend communicates with the Python backend using HTTP APIs. The backend handles authentication, account storage, external data retrieval and research processing. The React production build and Python API are served together from a Docker container on Render.

The public deployment does not contain the private trained model, training data or private evaluation artifacts.

## 📁 Project Structure

```text
FloodGuard-AI/
├── client/
│   ├── public/
│   ├── src/
│   │   ├── App.jsx
│   │   ├── App.css
│   │   ├── AuthWidget.jsx
│   │   ├── RegionalFloodMap.jsx
│   │   ├── RainfallAnalytics.jsx
│   │   ├── SatellitePage.jsx
│   │   ├── FloodDetection.jsx
│   │   ├── FinalMonitoring.jsx
│   │   ├── OfficialAlerts.jsx
│   │   ├── RiverOutlook.jsx
│   │   ├── ModelReadiness.jsx
│   │   ├── UserWorkspace.jsx
│   │   └── data/
│   ├── package.json
│   └── vite.config.js
├── backend/
│   ├── server.py
│   ├── run_local.py
│   ├── auth.py
│   ├── auth_store.py
│   ├── flood_detection.py
│   ├── flood_processing.py
│   ├── official_alerts.py
│   ├── river_forecast.py
│   ├── live_features.py
│   ├── ml_readiness.py
│   ├── portable_model.py
│   ├── train_flood_model.py
│   ├── requirements.txt
│   ├── requirements-sar.txt
│   ├── requirements-ml.txt
│   ├── .env.example
│   └── test_*.py
├── .github/
│   └── workflows/
│       └── ci.yml
├── .gitignore
├── Dockerfile
├── docker-compose.yml
├── render.yaml
├── DATA_LICENSES.md
└── README.md
```

## 🚀 Getting Started

### Prerequisites

- Python 3.11
- Node.js 22 and npm
- Git
- MongoDB Atlas account for cloud account storage (optional for local SQLite use)
- NASA Earthdata Login account for authenticated rainfall and other applicable data services

### 1. Clone the Repository

```powershell
git clone https://github.com/tharuntharun2250-ship-it/-FloodGuard-AI.git FloodGuard-AI
cd FloodGuard-AI
```

### 2. Backend Setup (Windows)

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-sar.txt
Copy-Item backend\.env.example backend\.env
```

Edit `backend/.env` with your own configuration. The example below contains placeholders only.

```dotenv
PORT=8787
AUTH_REGISTRATION_ENABLED=true
JWT_SECRET=replace_with_a_long_random_secret
SESSION_COOKIE_SECURE=false
SESSION_COOKIE_SAMESITE=Lax
DASHBOARD_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
MONGODB_URI=
NASA_EARTHDATA_TOKEN=
```

Generate a strong random JWT secret with Python:

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

Copy the generated value into the local environment file. Keep it consistent across restarts.

- Set `MONGODB_URI` to your own MongoDB connection string if using MongoDB. Without it, local account storage uses SQLite.
- Obtain your own NASA token from [Earthdata Login](https://urs.earthdata.nasa.gov/) and set `NASA_EARTHDATA_TOKEN` to enable authenticated rainfall retrieval.
- Additional research inputs and raster analysis may require separately configured services, credentials and compatible research artifacts.

Start the backend:

```powershell
.\.venv\Scripts\python.exe backend\run_local.py
```

The local backend listens at `http://127.0.0.1:8787`.

### 3. Frontend Setup

Open another terminal in the project directory:

```powershell
cd client
npm ci
npm run dev
```

Open http://localhost:5173 in your browser. Vite proxies API requests to the local Python backend.

### 4. Testing and Build

From the project root:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s backend -p "test*.py"

cd client
npm run lint:compatible
npm test
npm run build
```

The GitHub Actions CI workflow runs backend tests, frontend linting and tests, the frontend production build and a Docker build.

## 🧠 Machine Learning Research

The private Random Forest research model was trained and evaluated using historical flood-event data and five environmental features.

| Research metric | Result |
| --- | ---: |
| Historical samples | 6,599 |
| Historical flood events | 10 |
| Spatial blocks | 340 |
| Combined historical holdout accuracy | 81.12% |
| Recent exploratory accuracy | 75.00% |
| Recent exploratory balanced accuracy | 50.00% |
| Recent flooded candidates detected | 0 of 6 |

The recent exploratory evaluation included 24 samples from one event and two spatial blocks. Its accuracy matched the majority baseline, and it failed to detect any of the six flooded candidates. Historical accuracy does not demonstrate reliable real-world performance.

**Live AI predictions remain disabled pending independent scientific validation, input compatibility review and licensing clearance.** The public website does not produce an operational flood probability or confirmed inundation map.

## 🔐 Authentication and Security

- JWT-based authentication using HTTP-only session cookies
- Salted scrypt password hashing rather than plaintext passwords
- Hashed session-token storage and session expiry
- Authenticated account-specific analysis records
- Login rate limiting
- Backend environment variables for sensitive credentials
- HTTPS and secure session cookies for production deployment
- Database permissions scoped to the application's database

Never commit database credentials, JWT secrets, NASA user tokens, private environment files or private research datasets to GitHub.

## ☁️ Deployment

| Component | Platform |
| --- | --- |
| Frontend | Render (Docker) |
| Backend | Render (same Docker service) |
| Database | MongoDB Atlas |
| Source Code | GitHub |
| Continuous Integration | GitHub Actions |

For production, configure secrets through Render's Environment settings. Use HTTPS-compatible cookie settings, a strong JWT secret, the deployed application's origin and a dedicated MongoDB user with minimum required database privileges.

## 📸 Screenshots

Application screenshots can be added to showcase:

- Login and registration
- Flood monitoring dashboard
- Interactive flood monitoring map
- Weather and rainfall analytics
- Satellite imagery
- Location-based flood detection
- AI risk research and model readiness
- Analysis history

## 🔮 Future Enhancements

- Independent external and recent-event flood model validation
- Improved satellite coverage and quality checks
- Validated flood extent mapping from compatible radar observations
- Additional hydrological and terrain data integration
- Expanded official warning coverage and clearer location matching
- Improved near-real-time data freshness monitoring
- Account recovery and additional automated security tests
- Public model deployment only after scientific and licensing approval

## 🎯 Learning Outcomes

This project provided practical experience in:

- Full-stack web development using React and Python
- REST API design and third-party data integration
- MongoDB database integration and authentication
- Responsive dashboards, interactive maps and data visualization
- Satellite rainfall and geospatial data interpretation
- Machine learning evaluation and responsible reporting of limitations
- Docker containerization and cloud deployment
- Git, GitHub and continuous integration
- Production debugging and environment-secret management

## ⚠️ Research and Data Disclaimer

FloodGuard AI is an educational and portfolio research prototype. It does not replace official disaster warnings, confirm flood extent, or determine that any location is safe. Satellite rainfall estimates, model forecasts and radar change candidates are not ground-truth observations. Follow official authorities for emergency decisions.

Private training datasets, trained model artifacts, private evaluation files, database records and credentials are excluded from the public repository. Missing data is identified as unavailable. See [DATA_LICENSES.md](DATA_LICENSES.md) for licensing information.

## 👨‍💻 Developer

**Tharun P.**

B.Sc. Computer Science Graduate

Aspiring Full-Stack Developer

**GitHub:** https://github.com/tharuntharun2250-ship-it

**Built with React, Python, MongoDB, satellite data APIs and geospatial research tools.**

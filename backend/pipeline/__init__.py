"""Offline data pipeline: download OpenStreetMap data and load it into PostGIS.

Run these from `backend/`, not from the web app:

    python -m pipeline.import_network [--refresh]
    python -m pipeline.import_places [--refresh]
"""

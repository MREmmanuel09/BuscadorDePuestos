#!/usr/bin/env bash
# Lanzador corto para Linux/macOS: delega en el lanzador universal.
cd "$(dirname "$0")" || exit 1
exec python3 "Abrir Buscador de Puestos.py"

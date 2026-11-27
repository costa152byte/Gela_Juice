#!/usr/bin/env bash
# Script de build do Render: Settings -> Build Command: ./build.sh
set -o errexit

pip install -r requirements.txt
python manage.py collectstatic --noinput
python manage.py migrate
# Cria produtos/configuração só se ainda não existirem (não sobrescreve
# preços editados no admin).
python manage.py seed_gela

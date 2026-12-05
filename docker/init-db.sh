#!/bin/bash
# Corre uma única vez, na primeira arranque do PostgreSQL: cria as duas bases de dados (RNF12)
set -e
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" <<SQL
CREATE DATABASE camisa10_oltp;
CREATE DATABASE camisa10_dw;
SQL
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d camisa10_oltp -f /sql/01_oltp.sql
for f in 02_dw.sql 03_vistas.sql 04_papeis.sql; do
    psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d camisa10_dw -f /sql/$f
done

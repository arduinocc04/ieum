#!/usr/bin/sh

cd "$(dirname $1)"
lualatex $1
lwarpmk html
lwarpmk limages

#!/bin/sh
# Convierte la lista de dominios en reglas dnsmasq (bloquea dominio y subdominios).
grep -vE '^\s*(#|$)' /etc/blocklist_lg.txt \
  | awk '{print "address=/"$1"/0.0.0.0\naddress=/"$1"/::"}' > /etc/dnsmasq.d.block.conf
echo "[adblock_dns] $(grep -vcE '^\s*(#|$)' /etc/blocklist_lg.txt) dominios bloqueados"
exec dnsmasq -k --conf-file=/etc/dnsmasq.conf --conf-file=/etc/dnsmasq.d.block.conf

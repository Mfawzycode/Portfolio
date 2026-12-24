#!/bin/sh
# A throwaway certificate authority, created on your computer and trusted by the demo n8n container only.
set -e
[ -f /certs/server.crt ] && exit 0
cd /certs
openssl req -x509 -newkey rsa:2048 -nodes -days 365 -keyout ca.key -out ca.crt -subj "/CN=Sales desk demo CA" 2>/dev/null
openssl req -newkey rsa:2048 -nodes -keyout server.key -out server.csr -subj "/CN=simulator" 2>/dev/null
printf 'subjectAltName=DNS:graph.facebook.com,DNS:slack.com,DNS:hooks.slack.com\n' > san.txt
openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial -days 365 -extfile san.txt -out server.crt 2>/dev/null
rm -f ca.key server.csr san.txt
chmod 644 server.key ca.crt server.crt

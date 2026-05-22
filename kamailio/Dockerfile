FROM ghcr.io/kamailio/kamailio-ci:6.0.2-alpine

COPY kamailio.cfg /etc/kamailio/kamailio.cfg
COPY config /etc/kamailio/config

COPY kamailio-entrypoint.sh /usr/local/bin/kamailio-entrypoint.sh
RUN chmod +x /usr/local/bin/kamailio-entrypoint.sh

RUN apk add --no-cache sngrep


ENTRYPOINT ["/usr/local/bin/kamailio-entrypoint.sh"]

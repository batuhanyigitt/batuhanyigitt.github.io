# pg_dump of the same version as the database, plus restic. The base is the database image, already on this machine.
FROM pgvector/pgvector:pg16
RUN apt-get update \
    && apt-get install -y --no-install-recommends restic curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY deploy/backup.sh /usr/local/bin/ar-backup
ENTRYPOINT ["ar-backup"]
CMD ["schedule"]

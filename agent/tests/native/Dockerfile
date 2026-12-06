FROM kali-toolbox-toolbox:latest
USER root
RUN apt-get install -y --no-install-recommends redis-server mariadb-server-core
COPY tools/db_client.py /app/tools/db_client.py
COPY tests/native/check.py /tmp/check.py
USER toolbox
ENTRYPOINT ["python", "/tmp/check.py"]

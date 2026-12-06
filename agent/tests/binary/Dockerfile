ARG TOOLBOX_TEST_IMAGE=kali-toolbox-toolbox:latest
FROM ${TOOLBOX_TEST_IMAGE}
USER root
RUN apt-get install -y --no-install-recommends binutils-x86-64-linux-gnu
COPY tools/ /app/tools/
COPY tests/binary/ /checks/
USER toolbox
ENTRYPOINT ["/usr/bin/python3", "/checks/check.py"]

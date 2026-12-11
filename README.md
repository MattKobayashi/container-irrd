# container-irrd

IRRd and IRR Explorer in a container image.

## Configuration

Create appropriate configuration files and mount them into the container as shown below. An example configuration file can be found [here](https://irrd.readthedocs.io/en/stable/admins/configuration/#example-configuration-file), and a list of all available configuration options can be found [here](https://irrd.readthedocs.io/en/stable/admins/configuration/#configuration-options).

### Required `irrd.yaml` values

- `irrd.database_url`: `"postgresql://irrd:irrd@irrd_postgres/irrd"`
- `irrd.redis_url`: `"redis://irrd_redis"`
- `irrd.piddir`: `/opt/irrd`
- `irrd.user`: `irrd`
- `irrd.group`: `irrd`
- `irrd.server.http.url`: `"https://irrd.example.net"`

### Required `irrexplorer.yaml` values

- `irrexplorer.database_url`: `"postgresql://irrexplorer:irrexplorer@irrd_postgres/irrexplorer"`
- `irrexplorer.import_data_cron`: `"*/15 * * * *"`
- `irrexplorer.admin_database`: `irrd`
- `irrexplorer.admin_user`: `irrd`
- `irrexplorer.admin_password`: `irrd`

## Running

Start the daemon:

```shell
docker run \
  -d \
  --name irrd \
  --volume /path/to/irrd.yaml:/opt/irrd/irrd.yaml \
  --volume /path/to/irrexplorer.yaml:/opt/irrexplorer/irrexplorer.yaml \
  ghcr.io/mattkobayashi/irrd
```

## Reloading configuration

After changing `irrd.yaml`, reload IRRd without restarting the container:

```shell
docker kill --signal=SIGHUP irrd
```

The signal is forwarded to IRRd only, and the normal s6 supervision tree rescan still runs.

## Explanatory notes

- Review the prerequisites for irrd [here](https://irrd.readthedocs.io/en/stable/admins/deployment/#requirements).

- Omit the `log.logfile_path` setting from your configuration file. This will log the daemon's output to `stdout`, allowing you to view logs with the `docker logs` command.

- IRR Explorer's `IRRD_ENDPOINT` is automatically derived from `irrd.server.http.url` (and `irrd.server.http.port` for HTTP) in `irrd.yaml`.

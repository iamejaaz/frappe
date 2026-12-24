# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and Contributors
# License: MIT. See LICENSE
"""The `frappe` command: create and run a project without bench.

`frappe new <name>` creates the folders a bench would (`sites/` and `logs/`) and a site in it.
Inside a project, `frappe start` runs it and every other command is the bench command of that name.
"""

import os
import shutil
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from importlib.util import find_spec
from pathlib import Path
from urllib.parse import urlparse

import click

import frappe
from frappe.flow.daemon import lifecycle as flow_server

LOCAL_HOSTS = ("127.0.0.1", "localhost")
REDIS_SERVERS = ("redis-server", "valkey-server")
SITE_DATABASE = Path(__file__).parent / "database" / "sqlite" / "site_sqlite.db.gz"


def main():
	if sys.argv[1:2] == ["new"]:
		return new(sys.argv[2:], prog_name="frappe new")

	project = find_project()
	if not project:
		raise SystemExit("This folder is not a Frappe project. Create one with: frappe new <name>")
	enter_project(project)
	get_commands()(prog_name="frappe")


def find_project(start: Path | None = None) -> Path | None:
	start = start or Path.cwd()
	return next((path for path in (start, *start.parents) if (path / "sites" / "apps.txt").is_file()), None)


def enter_project(project: Path):
	os.environ.setdefault("FRAPPE_BENCH_ROOT", str(project))
	os.chdir(project / "sites")
	for app in Path("apps.txt").read_text().split():
		copy_app_source(app, project / "apps" / app)


def copy_app_source(app: str, target: Path):
	"""Lay out an app installed from a wheel like a checkout: its source files and a link to its package."""
	spec = find_spec(app)
	if not spec or not spec.origin:
		return

	package = Path(spec.origin).parent
	source = package / "_source"
	link = target / app
	if not source.is_dir() or (link.exists() and not link.is_symlink()):
		return

	manifest, copied_manifest = source / "pyproject.toml", target / "pyproject.toml"
	if (
		link.is_symlink()
		and link.readlink() == package
		and copied_manifest.is_file()
		and copied_manifest.stat().st_mtime == manifest.stat().st_mtime
	):
		return

	link.unlink(missing_ok=True)
	shutil.copytree(source, target, symlinks=True, dirs_exist_ok=True)
	link.symlink_to(package)


def get_commands() -> click.Group:
	from frappe.utils.bench_helper import get_app_groups

	group = get_app_groups()["frappe"]
	group.add_command(start)
	return group


@click.command(context_settings={"ignore_unknown_options": True})
@click.argument("name")
@click.option("--db-type", default="sqlite", type=click.Choice(["sqlite", "mariadb", "postgres"]))
@click.option("--admin-password", default="admin", help="Administrator password of the new site")
@click.option("--app", "apps", multiple=True, help="Installed app to add to the project and its site")
@click.option("--port", default=8000, help="Port of the web server")
@click.option("--start", "start_server", is_flag=True, default=False, help="Start the project once created")
@click.argument("site_options", nargs=-1, type=click.UNPROCESSED)
def new(name, db_type, admin_password, apps, port, start_server, site_options):
	"Create a project folder with a site in it. Other options are passed to new-site"
	project = Path(name).resolve()
	site = f"{project.name}.localhost"
	if project.exists():
		raise click.ClickException(f"{project} already exists")

	(project / "sites").mkdir(parents=True)
	(project / "logs").mkdir()
	(project / "sites" / "apps.txt").write_text("\n".join(["frappe", *apps]) + "\n")
	redis = f"redis://127.0.0.1:{get_free_port(port + 1)}"
	(project / "sites" / "common_site_config.json").write_text(
		frappe.as_json(
			{"redis_cache": redis, "redis_queue": redis, "socketio_port": port, "webserver_port": port}
		)
	)

	enter_project(project)
	link_assets()
	commands = get_commands()
	install_apps = [option for app in apps for option in ("--install-app", app)]
	site_options = ["--db-type", db_type, "--admin-password", admin_password, *install_apps, *site_options]
	if db_type == "sqlite" and not apps and SITE_DATABASE.exists() and "--source-sql" not in site_options:
		site_options += ["--source-sql", str(SITE_DATABASE)]
	with redis_servers():
		try:
			commands.main(["new-site", site, "--set-default", *site_options], standalone_mode=False)
			if "--source-sql" in site_options:
				commands.main(["--site", site, "set-admin-password", admin_password], standalone_mode=False)
		finally:
			flow_server.stop()

	click.secho(f"\nCreated {project}", fg="green")
	click.echo(f"Login as Administrator with the password: {admin_password}")
	if start_server:
		return commands.main(["start"], standalone_mode=False)
	click.echo(f"Start it with: cd {name} && frappe start")


def link_assets():
	"""Link the built assets and compile the translations of every app in apps.txt into sites/assets."""
	from frappe import bundler
	from frappe.gettext.translate import compile_translations

	frappe.init("", force=True)
	try:
		bundler.setup()
		missing = [
			path
			for path in bundler.app_paths
			if any(Path(path, "public").rglob("*.bundle.*")) and not Path(path, "public", "dist").is_dir()
		]
		if missing:
			raise click.ClickException(
				f"No built assets in {', '.join(missing)}. Install these apps from wheels that include them."
			)
		bundler.make_asset_dirs(verbose=False)
		bundler.write_assets_json()
		compile_translations(verbose=False)
	finally:
		frappe.destroy()


@click.command("start")
@click.option("--port", type=int, help="Port of the web server. Default is webserver_port or 8000")
@click.option("--host", default="127.0.0.1", help="Address to bind the web server to")
def start(port, host):
	"Run the web server, realtime, a background worker, the scheduler and redis"
	import uvicorn

	import frappe.app

	conf = frappe.get_common_site_config(".")
	port = port or conf.webserver_port or 8000
	frappe.app._site = os.environ.get("FRAPPE_SITE") or conf.default_site
	link_assets()
	os.environ["FRAPPE_SERVE_ASSETS"] = "1"

	with redis_servers():
		processes = [
			subprocess.Popen([sys.executable, "-m", "frappe.utils.bench_helper", "frappe", command])
			for command in ("worker", "schedule")
		]
		try:
			click.secho(f"\nFrappe is running on http://{host}:{port}\n", fg="green")
			uvicorn.run("frappe.asgi:application", host=host, port=port, log_level="warning")
		finally:
			stop_processes(processes)
			flow_server.stop()


@contextmanager
def redis_servers():
	"""Run the redis servers of common_site_config.json that are local and not running yet."""
	conf = frappe.get_common_site_config(".")
	processes = []
	try:
		processes += [start_redis(url) for url in {conf.redis_cache, conf.redis_queue} if needs_redis(url)]
		yield
	finally:
		stop_processes(processes)


def stop_processes(processes: list[subprocess.Popen]):
	for process in reversed(processes):
		process.terminate()
	for process in processes:
		process.wait()


def needs_redis(url: str) -> bool:
	address = urlparse(url)
	return address.hostname in LOCAL_HOSTS and not is_port_open(address.port)


def start_redis(url: str) -> subprocess.Popen:
	server = next((path for name in REDIS_SERVERS if (path := shutil.which(name))), None)
	if not server:
		raise click.ClickException(
			f"No redis is running at {url} and redis-server is not installed. "
			"Install redis, or set redis_cache and redis_queue in sites/common_site_config.json."
		)

	port = urlparse(url).port
	logs = Path("..", "logs").resolve()
	with open(logs / "redis.log", "a") as log:
		process = subprocess.Popen(
			[server, "--port", str(port), "--bind", "127.0.0.1", "--save", "", "--dir", str(logs)],
			stdout=log,
			stderr=log,
		)
	while not is_port_open(port):
		if process.poll() is not None:
			raise click.ClickException(f"redis did not start, see {logs / 'redis.log'}")
		time.sleep(0.05)
	return process


def is_port_open(port: int) -> bool:
	with socket.socket() as connection:
		return connection.connect_ex(("127.0.0.1", port)) == 0


def get_free_port(first: int) -> int:
	return next(port for port in range(first, 65536) if not is_port_open(port))


if __name__ == "__main__":
	main()

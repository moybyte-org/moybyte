mkdir -p /sd/moybyte/carts/jet.moy /sd/moybyte/system
printf '{"title": "Jet", "id": "kenny.a_long_name_for_a_jet"}' > /sd/moybyte/carts/jet.moy/manifest.json
printf 'pass\n' > /sd/moybyte/carts/jet.moy/main.py
printf '{"version": 1, "carts": {"jet.moy": {"id": "kenny.jet", "index": "", "name": "Jet", "version": 3, "module": null, "files": {}}}}' > /sd/moybyte/installed.json
printf 'service_run = {"kenny.a_long_name_for_a_jet": false, "mesh": true}\nservice_restart = {"kenny.a_long_name_for_a_jet": "always"}\n' > /sd/moybyte/system/settings
printf 'service_need = {"mesh": [9, "x"]}\nautorun_guard = {"service:kenny.a_long_name_for_a": 1}\n' >> /sd/moybyte/system/settings
printf 'autorun_off = ["service:mesh", "service:kenny.a_long_name_for_a", "front:kenny.a_long_name_for_a"]\ntheme = "dusk"\n' >> /sd/moybyte/system/settings
pkg remove kenny.jet
settings

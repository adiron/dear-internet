VENV = .venv
RUN = . $(VENV)/bin/activate &&

build: venv
	$(RUN) gftools builder sources/config.yaml
	rm -rf sources/instance_ufos sources/build.ninja sources/.ninja_log

test: build
	$(RUN) fontbakery check-googlefonts -l WARN --succinct fonts/ttf/*.ttf

venv: $(VENV)/touchfile

$(VENV)/touchfile: requirements.txt
	uv venv -q --clear -p 3.13 $(VENV)
	VIRTUAL_ENV=$(VENV) uv pip install -r requirements.txt
	touch $@

clean:
	rm -rf $(VENV) sources/instance_ufos

.PHONY: build test venv clean

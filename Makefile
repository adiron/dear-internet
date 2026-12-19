VENV = .venv
RUN = . $(VENV)/bin/activate &&

# The builder writes every format at once; the TTF stands in for all of them.
TTF = fonts/ttf/DialupScript-Regular.ttf

build: $(TTF)

$(TTF): sources/DialupScript.glyphs sources/config.yaml $(VENV)/touchfile
	$(RUN) gftools builder sources/config.yaml
	rm -rf sources/instance_ufos sources/build.ninja sources/.ninja_log

test: build
	$(RUN) python tests/test_capitals.py $(TTF)
	$(RUN) fontbakery check-googlefonts -l WARN --succinct fonts/ttf/*.ttf

proof: build
	$(RUN) python scripts/render_tests.py fonts/ttf/DialupScript-Regular.ttf tests/strings.txt tests/renders

# macOS: replace the installed copy and flush the font cache, so apps
# don't keep showing an old build with the same version number.
FONTS_DIR = $(HOME)/Library/Fonts

install: build
	-osascript -e 'quit app "Font Book"'
	rm -f $(FONTS_DIR)/DialupScript-*
	atsutil databases -removeUser
	-killall fontd
	cp fonts/otf/DialupScript-*.otf $(FONTS_DIR)/

venv: $(VENV)/touchfile

$(VENV)/touchfile: requirements.txt
	uv venv -q --clear -p 3.13 $(VENV)
	VIRTUAL_ENV=$(VENV) uv pip install -r requirements.txt
	touch $@

clean:
	rm -rf $(VENV) sources/instance_ufos

.PHONY: build test proof install venv clean

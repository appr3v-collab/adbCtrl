PYTHON := .venv/bin/python
PYINSTALLER := .venv/bin/pyinstaller
APP_NAME := adb-remote
ENTRY := phone_remote.py
DESKTOP_FILE := $(HOME)/.local/share/applications/adb-remote.desktop

.PHONY: help run test coverage build install-desktop clean all

help:
	@echo "Available targets:"
	@echo "  make run             - Launch phone_remote.py using .venv"
	@echo "  make test            - Run all unit tests with warnings enabled"
	@echo "  make build           - Run tests, then compile standalone dist/$(APP_NAME)"
	@echo "  make install-desktop - Point Kali menu shortcut to dist/$(APP_NAME)"
	@echo "  make clean           - Remove temporary build/, __pycache__, and .spec files"
	@echo "  make all             - Run test, build, install-desktop, and clean"

run:
	$(PYTHON) $(ENTRY)

test:
	$(PYTHON) -W default -m unittest discover -v -p "test_*.py"

build: test
	$(PYINSTALLER) --noconfirm --onefile --windowed \
		--name $(APP_NAME) \
		--collect-all tkinterdnd2 \
		--collect-all sv_ttk \
		--hidden-import PIL._tkinter_finder \
		--add-data "USER_MANUAL.md:." \
		$(ENTRY)

install-desktop:
	@mkdir -p $(HOME)/.local/share/applications
	@printf "[Desktop Entry]\nName=ADB Phone Controller\nComment=Control Android phone via ADB\nExec=$(CURDIR)/dist/$(APP_NAME)\nPath=$(CURDIR)\nIcon=phone\nTerminal=false\nType=Application\nCategories=Utility;Development;\n" > $(DESKTOP_FILE)
	@chmod +x $(DESKTOP_FILE)
	@echo "Updated desktop launcher: $(DESKTOP_FILE)"

clean:
	rm -rf build __pycache__ *.spec

all: build install-desktop clean
	@echo "Build complete! Standalone binary ready at dist/$(APP_NAME)"

coverage:
	.venv/bin/coverage run --source=phone_remote -m unittest discover -p "test_*.py"
	.venv/bin/coverage report -m

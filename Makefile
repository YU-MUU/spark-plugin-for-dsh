PYTHON ?= python3
.PHONY: test guard memory ledger
test: guard memory ledger

guard:
	$(PYTHON) -m unittest discover -s sparkguard/tests -v

memory:
	$(PYTHON) -m unittest discover -s sparkmemory/tests -v

ledger:
	$(PYTHON) -m unittest discover -s sparkledger/tests -v

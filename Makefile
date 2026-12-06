.PHONY: up migrate seed test test-last-seat down

up:
	docker compose up --build --wait

migrate:
	docker compose run --rm --build migrate

seed:
	docker compose exec -T api python -m app.seed

test:
	docker compose --profile test run --rm --build tests

test-last-seat:
	docker compose --profile test run --rm --build tests python -m pytest -q tests/test_bookings.py::test_two_clients_compete_for_last_seat

down:
	docker compose --profile test down

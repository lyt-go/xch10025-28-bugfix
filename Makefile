.PHONY: install backend frontend incident selfcheck

install:
	cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
	cd frontend && npm ci

backend:
	cd backend && ./run.sh

frontend:
	cd frontend && npm run dev

# 构建“羊 / 藏羚羊 同一台设备冲突现场”演示数据（幂等）。
incident:
	cd backend && .venv/bin/python scripts/seed_incident.py

# 两种数据变体 + 通用别名的端到端验收（临时库、隔离端口，65 项断言）。
selfcheck:
	backend/.venv/bin/python selfcheck/verify_workflow.py

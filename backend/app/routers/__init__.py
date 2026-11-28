"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import resource, cross_module, attribution

# Register fixed /api/cross and /api/attribution paths before /api/{module}/{entry_id}.
ROUTERS = [cross_module, attribution, resource]

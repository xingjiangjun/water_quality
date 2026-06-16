"""深度表格框架：TabNet 与 FT-Transformer（PyTorch，自动用 GPU）。

仅在 PyTorch 可用时由 algorithms.__init__ 导入注册。
小样本上通常不及梯度提升，作为"尝试 Transformer"的探索选项。
"""

from typing import Any

import numpy as np
import pandas as pd
import torch
import torch.nn as nn

from app.ml.algorithms.base import ParamSpec


def _device() -> str:
    return "cuda" if torch.cuda.is_available() else "cpu"


def _preprocess_fit(X: pd.DataFrame):
    from sklearn.impute import SimpleImputer
    from sklearn.preprocessing import StandardScaler

    imp = SimpleImputer(strategy="median")
    sc = StandardScaler()
    Xn = sc.fit_transform(imp.fit_transform(X.values))
    return Xn.astype(np.float32), imp, sc


# ---------- TabNet ----------

class TabNetAlgorithm:
    name = "tabnet"
    label = "TabNet"
    description = "注意力机制深度表格模型（pytorch-tabnet），带特征重要度，自动用 GPU。小样本上通常不及梯度提升。"
    handles_nan = False
    param_specs = [
        ParamSpec("max_epochs", "最大轮数", "int", 200, 10, 1000),
        ParamSpec("patience", "早停耐心", "int", 30, 5, 200),
        ParamSpec("n_d", "决策层宽度", "int", 16, 4, 64),
        ParamSpec("n_steps", "决策步数", "int", 3, 1, 10),
        ParamSpec("learning_rate", "学习率", "float", 0.02, 0.001, 0.5),
    ]

    def train(self, X: pd.DataFrame, y: pd.Series, params: dict[str, Any]) -> Any:
        from pytorch_tabnet.tab_model import TabNetRegressor

        Xn, imp, sc = _preprocess_fit(X)
        yn = y.values.reshape(-1, 1).astype(np.float32)
        # 末尾 10% 作验证集供早停（已按时间排序）
        cut = max(1, int(len(Xn) * 0.9))
        n_d = int(params["n_d"])
        batch = min(256, max(16, len(Xn) // 4))
        reg = TabNetRegressor(
            n_d=n_d, n_a=n_d, n_steps=int(params["n_steps"]),
            optimizer_params=dict(lr=params["learning_rate"]),
            seed=42, device_name=_device(), verbose=0,
        )
        reg.fit(
            Xn[:cut], yn[:cut],
            eval_set=[(Xn[cut:], yn[cut:])] if cut < len(Xn) else None,
            max_epochs=int(params["max_epochs"]), patience=int(params["patience"]),
            batch_size=batch, virtual_batch_size=max(8, batch // 2), drop_last=False,
        )
        return {"model": reg, "imputer": imp, "scaler": sc}

    def predict(self, model: Any, X: pd.DataFrame) -> np.ndarray:
        Xn = model["scaler"].transform(model["imputer"].transform(X.values)).astype(np.float32)
        return np.asarray(model["model"].predict(Xn), dtype=float).ravel()

    def feature_importance(self, model: Any, features: list[str]) -> dict[str, float] | None:
        imp = model["model"].feature_importances_
        return {f: round(float(v), 4) for f, v in zip(features, imp)}


# ---------- FT-Transformer（紧凑自实现） ----------

class _FTTransformerNet(nn.Module):
    """Feature Tokenizer + Transformer：每个数值特征 → d 维 token，加 [CLS]，
    经 Transformer 编码，取 CLS 输出回归。"""

    def __init__(self, n_features: int, d_token: int = 32, n_heads: int = 4, n_layers: int = 3, dropout: float = 0.1):
        super().__init__()
        self.weight = nn.Parameter(torch.randn(n_features, d_token) * 0.02)
        self.bias = nn.Parameter(torch.zeros(n_features, d_token))
        self.cls = nn.Parameter(torch.randn(1, 1, d_token) * 0.02)
        layer = nn.TransformerEncoderLayer(
            d_model=d_token, nhead=n_heads, dim_feedforward=d_token * 2,
            dropout=dropout, batch_first=True, activation="gelu",
        )
        self.encoder = nn.TransformerEncoder(layer, num_layers=n_layers)
        self.head = nn.Sequential(nn.LayerNorm(d_token), nn.Linear(d_token, 1))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: (B, F) → token (B, F, d)
        tokens = x.unsqueeze(-1) * self.weight + self.bias
        cls = self.cls.expand(x.shape[0], -1, -1)
        seq = torch.cat([cls, tokens], dim=1)
        enc = self.encoder(seq)
        return self.head(enc[:, 0]).squeeze(-1)


class FTTransformerAlgorithm:
    name = "ft_transformer"
    label = "FT-Transformer"
    description = "真正的表格 Transformer（特征 token + 多头注意力，自实现），自动用 GPU。纯数值小样本上大概率不及梯度提升，供尝试。"
    handles_nan = False
    param_specs = [
        ParamSpec("d_token", "token 维度", "int", 32, 8, 128),
        ParamSpec("n_layers", "Transformer 层数", "int", 3, 1, 8),
        ParamSpec("n_heads", "注意力头数", "int", 4, 1, 8),
        ParamSpec("max_epochs", "最大轮数", "int", 300, 20, 2000),
        ParamSpec("learning_rate", "学习率", "float", 0.001, 0.0001, 0.05),
    ]

    def train(self, X: pd.DataFrame, y: pd.Series, params: dict[str, Any]) -> Any:
        Xn, imp, sc = _preprocess_fit(X)
        yv = y.values.astype(np.float32)
        dev = _device()
        cut = max(1, int(len(Xn) * 0.9))
        Xtr = torch.tensor(Xn[:cut], device=dev)
        ytr = torch.tensor(yv[:cut], device=dev)
        Xva = torch.tensor(Xn[cut:], device=dev) if cut < len(Xn) else None
        yva = torch.tensor(yv[cut:], device=dev) if cut < len(Xn) else None

        d_token = int(params["d_token"])
        n_heads = int(params["n_heads"])
        if d_token % n_heads != 0:  # 头数须整除 token 维度
            n_heads = 4 if d_token % 4 == 0 else 1
        net = _FTTransformerNet(Xn.shape[1], d_token, n_heads, int(params["n_layers"])).to(dev)
        opt = torch.optim.AdamW(net.parameters(), lr=params["learning_rate"], weight_decay=1e-4)
        loss_fn = nn.MSELoss()
        batch = min(256, max(16, len(Xtr)))
        best_val, best_state, patience, bad = float("inf"), None, 40, 0

        for epoch in range(int(params["max_epochs"])):
            net.train()
            perm = torch.randperm(len(Xtr), device=dev)
            for i in range(0, len(Xtr), batch):
                idx = perm[i:i + batch]
                opt.zero_grad()
                loss = loss_fn(net(Xtr[idx]), ytr[idx])
                loss.backward()
                opt.step()
            if Xva is not None:
                net.eval()
                with torch.no_grad():
                    v = float(loss_fn(net(Xva), yva))
                if v < best_val - 1e-6:
                    best_val, best_state, bad = v, {k: t.detach().clone() for k, t in net.state_dict().items()}, 0
                else:
                    bad += 1
                    if bad >= patience:
                        break
        if best_state is not None:
            net.load_state_dict(best_state)
        net.eval()
        return {"net": net.cpu(), "imputer": imp, "scaler": sc, "n_features": Xn.shape[1]}

    def predict(self, model: Any, X: pd.DataFrame) -> np.ndarray:
        Xn = model["scaler"].transform(model["imputer"].transform(X.values)).astype(np.float32)
        net = model["net"]
        net.eval()
        with torch.no_grad():
            out = net(torch.tensor(Xn))
        return np.asarray(out, dtype=float).ravel()

    def feature_importance(self, model: Any, features: list[str]) -> dict[str, float] | None:
        return None

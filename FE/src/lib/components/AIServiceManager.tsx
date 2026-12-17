"use client";

import { useState } from "react";
import { Check, Cloud, Cpu, ExternalLink, Pencil, Plus, Radio, Server, ShieldCheck, Trash2, X } from "lucide-react";
import { ApiClientError, studioApi } from "../api/client";
import type { AIService } from "../types";

type Draft = Pick<AIService, "name" | "deployment" | "provider" | "baseUrl" | "model"> & {
  /** Typed API key (write-only). Kept only in component state, never in browser storage. */
  apiKey: string;
  /** Edit mode: remove the key already stored in the backend DB. */
  clearApiKey: boolean;
};
const emptyDraft: Draft = { name: "", deployment: "local", provider: "ace-step", baseUrl: "http://127.0.0.1:8001", model: "acestep-v15-turbo", apiKey: "", clearApiKey: false };
const needsApiKey = (draft: Pick<Draft, "deployment" | "provider">) =>
  draft.provider !== "dummy" && (draft.deployment === "cloud" || draft.provider === "gemini-lyria" || draft.provider === "custom");

export default function AIServiceManager({ services, onChange, onDefaultChange, onToast }: {
  services: AIService[];
  onChange: (services: AIService[]) => void;
  onDefaultChange: (id: string) => void;
  onToast: (message: string) => void;
}) {
  const [draft, setDraft] = useState<Draft | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [checkingId, setCheckingId] = useState<string | null>(null);

  const openNew = () => { setEditingId(null); setDraft({ ...emptyDraft }); };
  const openEdit = (service: AIService) => {
    setEditingId(service.id);
    setDraft({ name: service.name, deployment: service.deployment, provider: service.provider, baseUrl: service.baseUrl, model: service.model, apiKey: "", clearApiKey: false });
  };
  const editingService = editingId ? services.find((service) => service.id === editingId) : undefined;
  const saveDraft = async () => {
    if (!draft || !draft.name.trim() || !draft.model.trim()) return;
    if (draft.provider !== "dummy" && !draft.baseUrl.trim()) return;
    const normalizedUrl = draft.baseUrl.trim().replace(/\/$/, "");
    const typedKey = draft.apiKey.trim();
    // Fields safe to keep in FE state (the API key is intentionally excluded).
    const publicFields = { name: draft.name.trim(), deployment: draft.deployment, provider: draft.provider, baseUrl: normalizedUrl, model: draft.model.trim() };
    if (editingId) {
      try {
        const updated = await studioApi.updateAIService(editingId, {
          ...publicFields,
          ...(draft.clearApiKey ? { apiKey: "" } : typedKey ? { apiKey: typedKey } : {}),
        });
        onChange(services.map((service) => service.id === editingId ? updated : service));
        onToast("AI service updated");
      } catch (err) {
        if (err instanceof ApiClientError) {
          onToast(err.message);
          return;
        }
        onChange(services.map((service) => service.id === editingId ? { ...service, ...publicFields, connection: "unknown" } : service));
        onToast(typedKey || draft.clearApiKey ? "Backend offline: API key was not saved / バックエンド未接続のため API キーは保存されていません" : "Backend offline: AI service updated locally");
      }
    } else {
      try {
        const created = await studioApi.createAIService({
          ...publicFields,
          enabled: true,
          isDefault: services.length === 0,
          ...(typedKey ? { apiKey: typedKey } : {}),
        });
        onChange([...services, created]);
        onToast("AI service added");
      } catch (err) {
        if (err instanceof ApiClientError) {
          onToast(err.message);
          return;
        }
        const service: AIService = { ...publicFields, id: `ai-${Date.now()}`, enabled: true, isDefault: services.length === 0, connection: "unknown", hasSecret: false };
        onChange([...services, service]);
        onToast(typedKey ? "Backend offline: service added locally without API key / API キーは保存されていません" : "Backend offline: AI service added locally");
      }
    }
    setDraft(null);
    setEditingId(null);
  };
  const makeDefault = async (id: string) => {
    try {
      await studioApi.updateAIService(id, { isDefault: true, enabled: true });
      onChange(services.map((service) => ({ ...service, isDefault: service.id === id, enabled: service.id === id ? true : service.enabled })));
      onDefaultChange(id);
      onToast("Default generation service changed");
    } catch (err) {
      if (err instanceof ApiClientError) {
        onToast(err.message);
        return;
      }
      onChange(services.map((service) => ({ ...service, isDefault: service.id === id, enabled: service.id === id ? true : service.enabled })));
      onDefaultChange(id);
      onToast("Backend offline: default generation service changed locally");
    }
  };
  const toggleEnabled = async (id: string) => {
    const target = services.find((service) => service.id === id);
    if (!target) return;
    if (target.isDefault && target.enabled) {
      onToast("Choose another default service before disabling this one");
      return;
    }
    try {
      await studioApi.updateAIService(id, { enabled: !target.enabled });
      onChange(services.map((service) => service.id === id ? { ...service, enabled: !service.enabled } : service));
    } catch (err) {
      if (err instanceof ApiClientError) {
        onToast(err.message);
        return;
      }
      onChange(services.map((service) => service.id === id ? { ...service, enabled: !service.enabled } : service));
      onToast("Backend offline: service status updated locally");
    }
  };
  const removeService = async (service: AIService) => {
    if (services.length === 1) { onToast("Keep at least one AI service configured"); return; }
    if (service.isDefault) { onToast("Choose another default service before removing this one"); return; }
    try {
      await studioApi.deleteAIService(service.id);
      onChange(services.filter((item) => item.id !== service.id));
      onToast(`${service.name} removed`);
    } catch (err) {
      if (err instanceof ApiClientError) {
        onToast(err.message);
        return;
      }
      onChange(services.filter((item) => item.id !== service.id));
      onToast(`Backend offline: ${service.name} removed locally`);
    }
  };
  const providerName = (provider: AIService["provider"]) =>
    provider === "dummy" ? "Dummy (Offline Demo)"
      : provider === "ace-step" ? "ACE-Step 1.5"
      : provider === "gemini-lyria" ? "Gemini · Lyria"
      : "Custom endpoint";
  const checkConnection = async (service: AIService) => {
    setCheckingId(service.id);
    try {
      const result = await studioApi.checkAIServiceHealth(service.id);
      onChange(services.map((item): AIService => item.id === service.id ? result.service : item));
      if (result.online) {
        const latencySuffix = typeof result.latencyMs === "number" ? ` (${result.latencyMs}ms)` : "";
        onToast(`${service.name} is reachable${latencySuffix}`);
      } else {
        onToast(result.message || `${service.name} is unreachable`);
      }
    } catch (err) {
      if (err instanceof ApiClientError) {
        onToast(err.message);
        return;
      }
      if (service.provider === "gemini-lyria" || service.provider === "dummy" || !service.baseUrl) {
        onToast("Backend unreachable: start the FastAPI server to test this service");
        return;
      }
      try {
        const response = await fetch(`${service.baseUrl}/health`, { signal: AbortSignal.timeout(5000) });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        onChange(services.map((item): AIService => item.id === service.id ? { ...item, connection: "online" } : item));
        onToast(`${service.name} is reachable`);
      } catch {
        onChange(services.map((item): AIService => item.id === service.id ? { ...item, connection: "offline" } : item));
        onToast("Could not reach the service. Check that backend or service is running.");
      }
    } finally {
      setCheckingId(null);
    }
  };

  const changeProvider = (provider: Draft["provider"]) => {
    if (!draft) return;
    if (provider === "gemini-lyria") setDraft({ ...draft, provider, deployment: "cloud", baseUrl: "https://generativelanguage.googleapis.com/v1beta/interactions", model: "lyria-3.5" });
    else if (provider === "ace-step") setDraft({ ...draft, provider, deployment: "local", baseUrl: "http://127.0.0.1:8001", model: "acestep-v15-turbo" });
    else setDraft({ ...draft, provider });
  };

  return <div className="page-content ai-services-page">
      <div className="page-heading"><div><div className="eyebrow"><span className="eyebrow-icon"><Radio size={13} /></span> GENERATION SETUP / 生成設定</div><h1>AI services / AI サービス</h1><p>Choose where music generation runs and which service is used by default. / 生成先と既定のサービスを選びます。</p></div><button className="button button-primary" onClick={openNew}><Plus size={15} /> Add service / サービス追加</button></div>
    <div className="ai-service-intro"><span><ShieldCheck size={17} /></span><div><strong>Managed via the local FastAPI backend / ローカルの FastAPI バックエンドで管理されます</strong><p>Service addresses and model names are saved in the FastAPI backend database, and connection tests run through the backend. API keys are never stored in the browser; they are saved in the local backend database file. / 接続先とモデル名は FastAPI バックエンドに保存され、接続テストもバックエンド経由で実行されます。API キーはブラウザーには保存せず、ローカルのバックエンド DB ファイルに保存します。</p></div></div>
    <div className="ai-service-list">{services.map((service) => <article className={`ai-service-card ${!service.enabled ? "disabled" : ""}`} key={service.id}>
      <div className="ai-service-card-head"><span className={`ai-service-icon ${service.deployment}`}>{service.deployment === "local" ? <Cpu size={19} /> : <Cloud size={19} />}</span><div className="ai-service-title"><div><h2>{service.name}</h2>{service.isDefault && <span className="ai-default-badge"><Check size={11} /> DEFAULT / 既定</span>}</div><p>{providerName(service.provider)} <span>·</span> {service.deployment === "local" ? "Runs on this machine / この端末で実行" : "Cloud service / クラウド"}</p></div><span className={`ai-connection ${service.connection}`}><i />{service.connection === "online" ? "Online / 接続済み" : service.connection === "offline" ? "Unreachable / 接続不可" : "Not checked / 未確認"}</span></div>
      <div className="ai-service-details"><div><small>ENDPOINT / エンドポイント</small><strong>{service.baseUrl}</strong></div><div><small>MODEL / モデル</small><strong>{service.model}</strong></div><div><small>TYPE / 種別</small><strong>{service.deployment === "local" ? "Local / ローカル" : "Cloud / クラウド"}</strong></div>{needsApiKey(service) && <div><small>API KEY / API キー</small><strong>{service.hasSecret ? "Saved / 保存済み" : "Not set / 未設定"}</strong></div>}</div>
      {service.provider === "gemini-lyria" && !service.hasSecret && <p className="ai-gemini-note">Gemini API key is not set. Click edit and enter your API key. / API キーが未設定です。編集から API キーを入力してください。</p>}
      <div className="ai-service-card-foot"><label className="ai-toggle"><input type="checkbox" checked={service.enabled} onChange={() => toggleEnabled(service.id)} /><span /><b>{service.enabled ? "Enabled / 有効" : "Disabled / 無効"}</b></label><div className="ai-service-actions"><button className="button button-quiet" onClick={() => void checkConnection(service)} disabled={checkingId === service.id}>{checkingId === service.id ? <span className="loading-spinner" /> : <Radio size={14} />} Test connection / 接続テスト</button>{!service.isDefault && <button className="button button-quiet" onClick={() => makeDefault(service.id)}>Make default / 既定にする</button>}<button className="ai-icon-action" aria-label={`Edit ${service.name} / 編集`} onClick={() => openEdit(service)}><Pencil size={15} /></button><button className="ai-icon-action danger" aria-label={`Remove ${service.name} / 削除`} onClick={() => removeService(service)}><Trash2 size={15} /></button></div></div>
    </article>)}
      {!services.length && <div className="ai-empty"><Server size={23} /><strong>No AI services yet / AI サービスがありません</strong><p>Add an ACE-Step local server or a cloud service endpoint. / ACE-Step のローカルサーバーまたはクラウド接続先を追加します。</p><button className="button button-primary" onClick={openNew}><Plus size={14} /> Add service / 追加</button></div>}
    </div>
    <section className="ace-step-guide"><div className="ace-guide-icon"><Cpu size={18} /></div><div><span className="eyebrow">LOCAL OPTION / ローカル</span><h2>Run ACE-Step 1.5 on Ubuntu / Ubuntu で実行</h2><p>Start the ACE-Step API on your Ubuntu machine, then point the local service at <code>http://127.0.0.1:8001</code>. / Ubuntu で ACE-Step API を起動し、ローカル接続先を指定します。</p><pre><code>uv run acestep-api</code></pre><a href="https://github.com/ace-step/ACE-Step-1.5" target="_blank" rel="noreferrer">Setup and hardware guide / 導入・ハードウェアガイド <ExternalLink size={13} /></a></div></section>

    {draft && <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) setDraft(null); }}><section className="modal-card ai-service-modal" role="dialog" aria-modal="true" aria-labelledby="ai-modal-title">
      <div className="modal-heading"><div><span className="modal-icon"><Server size={17} /></span><span><strong id="ai-modal-title">{editingId ? "Edit AI service / AI サービス編集" : "Add AI service / AI サービス追加"}</strong><small>Configure a local or hosted music generation endpoint. / ローカルまたはクラウドの生成先を設定します。</small></span></div><button onClick={() => setDraft(null)} aria-label="Close / 閉じる"><X size={18} /></button></div>
      <div className="ai-form-grid"><label>SERVICE NAME / サービス名<input autoFocus value={draft.name} onChange={(event) => setDraft({ ...draft, name: event.target.value })} placeholder="e.g. ACE-Step on Ubuntu" /></label><label>RUNS ON / 実行環境<select value={draft.deployment} onChange={(event) => setDraft({ ...draft, deployment: event.target.value as Draft["deployment"] })}><option value="local">This machine (local) / ローカル</option><option value="cloud">Cloud endpoint / クラウド</option></select></label><label>PROVIDER / プロバイダー<select value={draft.provider} disabled={editingService?.provider === "dummy"} onChange={(event) => changeProvider(event.target.value as Draft["provider"])}>{draft.provider === "dummy" && <option value="dummy">Dummy (Offline Demo)</option>}<option value="ace-step">ACE-Step 1.5</option><option value="gemini-lyria">Gemini · Lyria 3.5</option><option value="custom">Custom API / カスタム API</option></select></label><label>MODEL / モデル<input value={draft.model} onChange={(event) => setDraft({ ...draft, model: event.target.value })} placeholder="acestep-v15-turbo" /></label><label className="full">API ENDPOINT / API エンドポイント<input type="url" value={draft.baseUrl} onChange={(event) => setDraft({ ...draft, baseUrl: event.target.value })} placeholder="http://127.0.0.1:8001" /></label>{needsApiKey(draft) && <label className="full">API KEY / API キー<input type="password" autoComplete="off" spellCheck={false} value={draft.apiKey} disabled={draft.clearApiKey} onChange={(event) => setDraft({ ...draft, apiKey: event.target.value })} placeholder={editingService?.hasSecret ? "Saved — leave blank to keep / 保存済み（空欄なら変更なし）" : "Paste your API key / API キーを入力"} /></label>}{needsApiKey(draft) && editingService?.hasSecret && <label className="full ai-toggle"><input type="checkbox" checked={draft.clearApiKey} onChange={(event) => setDraft({ ...draft, clearApiKey: event.target.checked, apiKey: "" })} /><span /><b>Remove saved API key / 保存済みの API キーを削除</b></label>}</div>
      <div className="ai-secret-note"><ShieldCheck size={15} /><span>The API key is sent once to the local FastAPI backend and saved in its database file. It is never stored in the browser or shown again. / API キーはローカルの FastAPI バックエンドに送信され、DB ファイルに保存されます。ブラウザーには保存されず、再表示もされません。</span></div>
      <div className="modal-actions"><button onClick={() => setDraft(null)}>Cancel / キャンセル</button><button className="button button-primary" disabled={!draft.name.trim() || (draft.provider !== "dummy" && !draft.baseUrl.trim()) || !draft.model.trim()} onClick={() => void saveDraft()}>{editingId ? "Save changes / 保存" : "Add service / 追加"}</button></div>
    </section></div>}
  </div>;
}

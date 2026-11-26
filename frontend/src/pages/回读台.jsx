import React, { useEffect, useState } from "react";
import { get, postFixture } from "../api.js";

export default function 回读台() {
  const [正, set正] = useState([]);
  const [旁, set旁] = useState([]);
  const [门, set门] = useState([]);
  const [版本态, set版本态] = useState({});
  const [讯, set讯] = useState("");
  const 刷 = async () => {
    const [a, b, c, d] = await Promise.all([
      get("/回读证"), get("/回声旁证"), get("/放量门"), get("/开关版本"),
    ]);
    set正(a); set旁(b); set门(c);
    // 版本键 -> 当前版本态。旁证行以此明示「已失效 / 已回滚」，不靠文案猜。
    set版本态(Object.fromEntries(d.map((v) => [v.版本键, v.状态])));
  };
  useEffect(() => { 刷().catch((e) => set讯(String(e))); }, []);

  const 收口态 = (v) => ["已失效", "已回滚"].includes(v);

  return (
    <div>
      <h1 className="题">回读台</h1>
      <p className="述">
        边缘对下发票的确认。票/版本仍有效 → 正式确认；版本已失效后的迟到回声 → 只落旁证，
        正式确认计数不增，放量门继续拒。
      </p>
      <div className="行">
        <button onClick={async () => { await postFixture("回读样例"); await 刷(); set讯("已灌回读样例"); }}>灌回读样例</button>
        <button className="次" onClick={async () => { await postFixture("场景-确认后失效再回声"); await 刷(); set讯("已跑「确认后失效再回声」场景"); }}>跑失效回声场景</button>
        <button className="次" onClick={() => 刷()}>刷新</button>
      </div>
      {讯 && <p className="讯">{讯}</p>}

      <h2 className="小题">正式确认集</h2>
      {!正.length ? <div className="空态">尚无正式回读证</div> : (
        <table>
          <thead><tr><th>证号</th><th>票号</th><th>边缘</th><th>所见版本</th><th>结果</th></tr></thead>
          <tbody>{正.map((r) => (
            <tr key={r.证号}><td>{r.证号}</td><td>{r.票号}</td><td>{r.边缘键}</td>
            <td>{r.所见版本键}</td>
            <td><span className={"徽章 " + (r.结果 === "确认" ? "通" : "败")}>{r.结果}</span></td></tr>
          ))}</tbody>
        </table>
      )}

      <h2 className="小题">迟到回声 · 旁证</h2>
      <p className="述 小述">
        下列回声回读成功但票/版本已失效：<b>已拒收进正式确认集</b>，仅留旁证行。
      </p>
      {!旁.length ? <div className="空态">无旁证行</div> : (
        <table>
          <thead><tr><th>行号</th><th>旁证号</th><th>票号</th><th>边缘</th><th>所见版本</th><th>纪元</th><th>回读</th><th>裁定</th><th>版本态</th><th>处置</th></tr></thead>
          <tbody>{旁.map((p) => {
            const 态 = 版本态[p.版本键] || "";
            return (
              <tr key={p.旁证号}><td>{p.旁证行号}</td><td>{p.旁证号}</td><td>{p.票号}</td>
              <td>{p.边缘键}</td><td>{p.所见版本键}</td><td>{p.纪元}</td>
              <td><span className={"徽章 " + (p.回读成功 ? "通" : "败")}>{p.回读成功 ? "回读成功" : "回读失败"}</span></td>
              <td><span className="徽章 败">{p.裁定}</span></td>
              <td><span className={"徽章 " + (收口态(态) ? "败" : "信")}>{态 || "—"}</span>
                {收口态(态) && <span className="小注"> 正式确认不增</span>}</td>
              <td>{p.处置}</td></tr>
            );
          })}</tbody>
        </table>
      )}

      <h2 className="小题">放量门判定</h2>
      {!门.length ? <div className="空态">尚无放量门判定</div> : (
        <table>
          <thead><tr><th>#</th><th>票号</th><th>判定</th><th>正式确认</th><th>旁证（不计）</th><th>版本态</th><th>版本有效</th><th>否决因</th></tr></thead>
          <tbody>{门.map((g) => (
            <tr key={g.编号}><td>{g.编号}</td><td>{g.票号}</td>
            <td><span className={"徽章 " + (g.判定 === "放行" ? "通" : "败")}>{g.判定}</span></td>
            <td>{g.正式确认数}</td><td>{g.旁证数}</td><td>{g.版本态}</td>
            <td><span className={"徽章 " + (g.版本有效 ? "通" : "败")}>{g.版本有效 ? "有效" : "无效"}</span></td>
            <td>{g.否决因}</td></tr>
          ))}</tbody>
        </table>
      )}
    </div>
  );
}

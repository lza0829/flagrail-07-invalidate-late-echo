import React, { useEffect, useState } from "react";
import { get, postFixture } from "../api.js";

export default function 命运账() {
  const [rows, setRows] = useState([]);
  const [票号, set票号] = useState("");
  const [翻, set翻] = useState(null);
  const [讯, set讯] = useState("");
  const 刷 = async () => setRows(await get("/命运账"));
  useEffect(() => { 刷().catch((e) => set讯(String(e))); }, []);

  const 翻票 = async () => {
    if (!票号.trim()) return;
    try {
      set翻(await get(`/票翻查?票号=${encodeURIComponent(票号.trim())}`));
      set讯("");
    } catch (e) {
      set翻(null);
      set讯(String(e));
    }
  };

  return (
    <div>
      <h1 className="题">命运账</h1>
      <p className="述">
        回滚 / 失效 / 回声旁证写命运。回滚票必须落命运条，否则贯验失败。
        失效后迟到回声落「旁证」命运，说明里带旁证行号与边缘键，可按票号翻回。
      </p>
      <div className="行">
        <button className="焰" onClick={async () => { await postFixture("回滚样例"); await 刷(); set讯("已灌回滚样例"); }}>灌回滚样例</button>
        <button className="次" onClick={() => 刷()}>刷新</button>
      </div>
      {讯 && <p className="讯">{讯}</p>}
      {!rows.length ? <div className="空态">尚无命运条</div> : (
        <table>
          <thead><tr><th>#</th><th>对象类型</th><th>对象键</th><th>命运</th><th>时刻</th><th>说明</th></tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r.编号}><td>{r.编号}</td><td>{r.对象类型}</td><td>{r.对象键}</td>
            <td><span className={"徽章 " + (r.命运 === "旁证" ? "信" : "败")}>{r.命运}</span></td>
            <td>{r.时刻}</td><td>{r.说明}</td></tr>
          ))}</tbody>
        </table>
      )}

      <h2 className="小题">按票号翻旁证行</h2>
      <div className="行">
        <input className="填" value={票号} onChange={(e) => set票号(e.target.value)}
          placeholder="票号（如 票-checkout.new_tax@3-gray10）" onKeyDown={(e) => e.key === "Enter" && 翻票()} />
        <button onClick={翻票}>翻查</button>
      </div>
      {翻 && (
        <div className="翻档">
          <div className="翻行">
            <span>票态<b>{翻.票.状态}</b></span>
            <span>版本态<b>{翻.版本态}</b></span>
            <span>正式确认数<b>{翻.正式确认数}</b></span>
            <span>旁证数<b>{翻.旁证数}</b></span>
          </div>
          {!!翻.旁证.length && (
            <>
              <h3 className="微题">旁证行</h3>
              <table>
                <thead><tr><th>行号</th><th>旁证号</th><th>边缘</th><th>纪元</th><th>边缘键册</th><th>处置</th></tr></thead>
                <tbody>{翻.旁证.map((p) => (
                  <tr key={p.旁证号}><td>{p.旁证行号}</td><td>{p.旁证号}</td><td>{p.边缘键}</td>
                  <td>{p.纪元}</td><td className="mono">{p.边缘键册}</td><td>{p.处置}</td></tr>
                ))}</tbody>
              </table>
            </>
          )}
          {!!翻.放量门.length && (
            <>
              <h3 className="微题">放量门（最近）</h3>
              <table>
                <thead><tr><th>#</th><th>判定</th><th>正式确认</th><th>旁证（不计）</th><th>版本有效</th><th>否决因</th></tr></thead>
                <tbody>{翻.放量门.map((g) => (
                  <tr key={g.编号}><td>{g.编号}</td>
                  <td><span className={"徽章 " + (g.判定 === "放行" ? "通" : "败")}>{g.判定}</span></td>
                  <td>{g.正式确认数}</td><td>{g.旁证数}</td>
                  <td>{g.版本有效 ? "有效" : "无效"}</td><td>{g.否决因}</td></tr>
                ))}</tbody>
              </table>
            </>
          )}
        </div>
      )}
    </div>
  );
}

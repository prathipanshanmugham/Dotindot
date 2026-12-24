/** On a slow line answers can overtake each other: tap "Last month" right after "This month" and this month's rows may arrive last.
    A question asked with { latest: true } gets, if a newer one to the same address was asked meanwhile, the newer one's answer. (latest: "name" for
    pages whose address itself changes.) */
export const withLatest = (http) => {
  const newest = new Map();
  const get = http.get.bind(http);
  http.get = (url, cfg) => {
    if (!cfg?.latest) return get(url, cfg);
    const key = cfg.latest === true ? url : cfg.latest;
    const mine = get(url, cfg).then(
      (r) => (newest.get(key) === mine ? r : newest.get(key)),
      (e) => { if (newest.get(key) === mine) throw e; return newest.get(key); });
    newest.set(key, mine);
    return mine;
  };
  return http;
};

// what a request carries, to tell two of them apart; undefined when that can't be told
const says = (d) => {
  if (d == null) return "";
  if (d instanceof FormData) return JSON.stringify([...d.entries()].map(([k, v]) => [k, v instanceof Blob ? [v.name, v.size, v.lastModified] : v]));
  if (d instanceof Blob || d instanceof ArrayBuffer) return undefined;
  try { return JSON.stringify(d); } catch { return undefined; }
};

/** One press, one request: a second tap on Save while the first is still on its way joins it, instead of adding the payment, the bonus or the
    client twice. */
export const withOnce = (http) => {
  const going = new Map();
  const once = (name, body) => {
    const send = http[name].bind(http);
    http[name] = (url, ...rest) => {
      const what = body ? says(rest[0]) : "";
      if (what === undefined) return send(url, ...rest);
      const key = `${name} ${url} ${what} ${says((body ? rest[1] : rest[0])?.params)}`;
      if (!going.has(key)) going.set(key, send(url, ...rest).finally(() => going.delete(key)));
      return going.get(key);
    };
  };
  ["post", "put", "patch"].forEach((n) => once(n, true));
  once("delete", false);
  return http;
};

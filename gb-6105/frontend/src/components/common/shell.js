import { Roles } from "../../constants/roles.js";
import { routes } from "../../router/router.js";
import { el } from "../../utils/dom.js";

const navigationLabels = {
  overview: 0,
  cases: 1,
  corrections: "更正单/补单",
  runs: 2,
  evidence: 3,
};

export function shell(config, user, route, page, signOut) {
  const links = routes.map(name => {
    const labelIndex = navigationLabels[name];
    const label = typeof labelIndex === "number" ? config.modules[labelIndex] : labelIndex;
    return el("a", {
      href: `#${name}`, "aria-current": route.name === name ? "page" : null,
    }, label);
  });
  return el("div", {class: "shell"},
    el("aside", {class: "rail"},
      el("a", {class: "brand", href: "#overview"}, config.title),
      el("p", {class: "rail-direction"}, config.direction),
      el("nav", {"aria-label": "业务模块"}, links),
      el("div", {class: "rail-user"}, el("span", {}, Roles[user.role]),
        el("button", {class: "quiet", onclick: signOut, type: "button"}, "退出"))),
    el("main", {id: "content", class: "workspace", "data-route": route.id ? `${route.name}/${route.id}` : route.name}, page));
}

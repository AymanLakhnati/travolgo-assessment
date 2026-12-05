/*
 * Small DOM builders. Text only ever enters the page through textContent or
 * text nodes; no markup strings are parsed anywhere in the explorer.
 */
(function () {
  "use strict";
  var SVG_NS = "http://www.w3.org/2000/svg";
  var UI = (window.ExplorerUI = window.ExplorerUI || {});

  function apply(node, attrs) {
    Object.keys(attrs || {}).forEach(function (name) {
      var value = attrs[name];
      if (value === null || value === undefined || value === false) return;
      if (name === "text") node.textContent = value;
      else if (name === "on") {
        Object.keys(value).forEach(function (type) { node.addEventListener(type, value[type]); });
      } else if (name === "vars") {
        /* Custom properties go through the CSSOM, which the content policy allows. */
        Object.keys(value).forEach(function (k) { node.style.setProperty("--" + k, value[k]); });
      } else node.setAttribute(name, value === true ? "" : value);
    });
  }

  function append(node, children) {
    children.forEach(function (child) {
      if (child === null || child === undefined || child === false) return;
      if (Array.isArray(child)) append(node, child);
      else node.appendChild(typeof child === "object" ? child : document.createTextNode(String(child)));
    });
    return node;
  }

  function h(tag, attrs) {
    var node = document.createElement(tag);
    apply(node, attrs);
    return append(node, Array.prototype.slice.call(arguments, 2));
  }

  function s(tag, attrs) {
    var node = document.createElementNS(SVG_NS, tag);
    apply(node, attrs);
    return append(node, Array.prototype.slice.call(arguments, 2));
  }

  function fill(node) {
    node.replaceChildren();
    return append(node, Array.prototype.slice.call(arguments, 1));
  }

  UI.h = h;
  UI.s = s;
  UI.fill = fill;
})();

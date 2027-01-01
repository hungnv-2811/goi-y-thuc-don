"use strict";
// dùng chung cho trang thực đơn (app.js) và trang quản trị (admin.js)
const $ = id => document.getElementById(id), $$ = (s, r = document) => [...r.querySelectorAll(s)], R = Math.round;
// mọi chữ từ người dùng hay CSDL phải qua esc trước khi vào innerHTML
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const plain = s => s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/g, "d");

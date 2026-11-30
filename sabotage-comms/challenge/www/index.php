<?php
$php = PHP_VERSION;
$uid = function_exists('posix_getuid') ? posix_getuid() : getmyuid();
header('X-Comms-Console: skeld-legacy');
?><!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Skeld Comms</title>
<style>
  :root{
    color-scheme: dark;
    --bg:#000000; --ink:#b9c2cd; --dim:#5d6672; --ok:#79b58a;
    --mono: ui-monospace,"SF Mono",Menlo,Consolas,"Liberation Mono",monospace;
  }
  html,body{margin:0;background:var(--bg);}
  body{
    color:var(--ink); font-family:var(--mono); font-size:14px; line-height:1.7;
    padding-left:max(16px,env(safe-area-inset-left,0px));
    padding-right:max(16px,env(safe-area-inset-right,0px));
    padding-block:16vh;
  }
  main{max-width:360px;margin:0 auto;}
  dl{display:grid;grid-template-columns:auto 1fr;gap:3px 20px;margin:0;}
  dt{color:var(--dim);}
  dd{margin:0;text-align:right;font-variant-numeric:tabular-nums;}
  .ok{color:var(--ok);}
</style>
</head>
<body>
<main>
  <dl>
    <dt>status</dt><dd class="ok">online</dd>
    <dt>uplink</dt><dd>nominal</dd>
    <dt>node</dt><dd>skeld-comms <?= htmlspecialchars($php) ?></dd>
    <dt>operator</dt><dd>uid <?= (int)$uid ?></dd>
  </dl>
</main>
</body>
</html>

<?php
$updateId = $argv[1] ?? null;
$usePack = $argv[2] ?? null;
if(!$updateId || !$usePack) exit(2);
$editions = array_slice($argv, 3);
require_once dirname(__FILE__).'/api/get.php';
$result = uupGetFiles($updateId, $usePack, $editions);
if(isset($result['error'])) { fwrite(STDERR, $result['error']."\n"); exit(1); }
echo json_encode($result, JSON_PRETTY_PRINT|JSON_UNESCAPED_SLASHES), "\n";

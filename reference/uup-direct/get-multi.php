<?php
$updateId = $argv[1] ?? null;
$usePack = $argv[2] ?? null;
if(!$updateId || !$usePack) { fwrite(STDERR, "usage: php get-multi.php UPDATE LANG EDITION...\n"); exit(2); }
$editions = array_slice($argv, 3);
require_once dirname(__FILE__).'/api/get.php';
$files = uupGetFiles($updateId, $usePack, $editions);
if(isset($files['error'])) { fwrite(STDERR, "error: {$files['error']}\n"); exit(1); }
$files = $files['files'];
$keys = array_keys($files);
usort($keys, function($a,$b) use ($files) { return $files[$a]['size'] <=> $files[$b]['size']; });
foreach($keys as $val) {
    echo $files[$val]['url']."\n";
    echo '  out='.$val."\n";
    echo '  checksum=sha-1='.$files[$val]['sha1']."\n\n";
}

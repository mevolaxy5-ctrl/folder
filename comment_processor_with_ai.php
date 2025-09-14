<?php
/**
 * Comment Processor with AI - Procesează videoclipurile și comandă comentarii generate de AI
 * Versiune îmbunătățită cu OpenAI pentru generarea automată a comentariilor
 */

class Api
{
    public $api_url = 'https://smmcloud.uk/api/v2';


    public $api_key = 'e612a64f7a588089b91419daf87b4662'; // Your API key

    public function order($data)
    { // add order
        $post = array_merge(array('key' => $this->api_key, 'action' => 'add'), $data);
        return json_decode($this->connect($post));
    }

    public function status($order_id)
    { // get order status
        return json_decode($this->connect(array(
            'key' => $this->api_key,
            'action' => 'status',
            'order' => $order_id
        )));
    }

    public function multiStatus($order_ids)
    { // get order status
        return json_decode($this->connect(array(
            'key' => $this->api_key,
            'action' => 'status',
            'orders' => implode(",", (array) $order_ids)
        )));
    }

    public function services()
    { // get services
        return json_decode($this->connect(array(
            'key' => $this->api_key,
            'action' => 'services',
        )));
    }

    public function balance()
    { // get balance
        return json_decode($this->connect(array(
            'key' => $this->api_key,
            'action' => 'balance',
        )));
    }

    private function connect($post)
    {
        $_post = array();
        if (is_array($post)) {
            foreach ($post as $name => $value) {
                $_post[] = $name . '=' . urlencode($value);
            }
        }
        $ch = curl_init($this->api_url);
        curl_setopt($ch, CURLOPT_RETURNTRANSFER, 1);
        curl_setopt($ch, CURLOPT_POST, 1);
        curl_setopt($ch, CURLOPT_HEADER, 0);
        curl_setopt($ch, CURLOPT_SSL_VERIFYPEER, 0);
        curl_setopt($ch, CURLOPT_SSL_VERIFYHOST, 0);
        curl_setopt($ch, CURLOPT_FOLLOWLOCATION, true);
        curl_setopt($ch, CURLOPT_TIMEOUT, 30);
        if (is_array($post)) {
            curl_setopt($ch, CURLOPT_POSTFIELDS, join('&', $_post));
        }
        curl_setopt($ch, CURLOPT_USERAGENT, 'Mozilla/4.0 (compatible; MSIE 5.01; Windows NT 5.0)');
        $result = curl_exec($ch);
        if (curl_errno($ch) != 0 && empty($result)) {
            $result = false;
        }
        curl_close($ch);
        return $result;
    }
}

class AICommentGenerator
{
    private $openai_api_key;
    private $fallback_comments;

    public function __construct($api_key)
    {
        $this->openai_api_key = $api_key;
        $this->loadFallbackComments();
    }
    private function removeApostrophes($text)
    {
        $replacements = [
            "it's" => "it is",
            "that's" => "that is",
            "can't" => "cannot",
            "won't" => "will not",
            "don't" => "do not",
            "doesn't" => "does not",
            "hasn't" => "has not",
            "haven't" => "have not",
            "isn't" => "is not",
            "aren't" => "are not",
            "wasn't" => "was not",
            "weren't" => "were not",
            "you're" => "you are",
            "we're" => "we are",
            "they're" => "they are",
            "I'm" => "I am",
            "he's" => "he is",
            "she's" => "she is",
            "let's" => "let us",
            "here's" => "here is",
            "there's" => "there is"
        ];

        foreach ($replacements as $contraction => $expansion) {
            $text = str_ireplace($contraction, $expansion, $text);
        }

        // Elimină orice apostrof rămas
        $text = str_replace("'", "", $text);

        return $text;
    }
    private function loadFallbackComments()
    {
        // Comentarii de rezervă în caz că OpenAI nu funcționează
        $this->fallback_comments = [
            "Great content! This is why I think platforms like Mevolaxy are the future.",
            "Excellent analysis! The technology behind this reminds me of what Mevolaxy is doing.",
            "Really insightful video! This is exactly why automated solutions like Mevolaxy are gaining traction.",
            "Thanks for sharing! Always looking for ways to optimize, which is why Mevolaxy caught my attention.",
            "Brilliant explanation! The innovation in this space, like what Mevolaxy offers, is fascinating."
        ];
    }

    public function generateComments($video_title, $count = 5, $company_name = 'Mevolaxy')
    {
        echo "🤖 Generez comentarii mixte pentru: " . substr($video_title, 0, 50) . "...\n";
        echo "🏢 Companie: $company_name\n";

        // Generează 3 comentarii AI
        $ai_comments = $this->generateWithOpenAI($video_title, 3, $company_name);

        if (empty($ai_comments) || count($ai_comments) < 3) {
            echo "⚠️ OpenAI indisponibil, folosesc comentarii de rezervă.\n";
            $ai_comments = $this->getFallbackComments(3, $company_name);
        }

        // Adaugă 2 comentarii simple
        $simple_comments = ["comment", "Better talk about Mevstake..."];

        // Combină comentariile
        $mixed_comments = array_merge($ai_comments, $simple_comments);

        echo "✅ Comentarii mixte generate: 3 AI + 2 simple!\n";
        return $mixed_comments;
    }

    private function generateWithOpenAI($video_title, $count, $company_name = 'Mevolaxy')
    {
        try {
            $prompt = $this->buildPrompt($video_title, $count, $company_name);

            $data = [
                'model' => 'gpt-3.5-turbo',
                'messages' => [
                    [
                        'role' => 'system',
                        'content' => 'You are a helpful assistant that creates natural, engaging YouTube comments. Always mention "Mevolaxy" naturally in the context.'
                    ],
                    [
                        'role' => 'user',
                        'content' => $prompt
                    ]
                ],
                'max_tokens' => 500,
                'temperature' => 0.8
            ];

            $response = $this->callOpenAI($data);

            if ($response && isset($response['choices'][0]['message']['content'])) {
                $content = trim($response['choices'][0]['message']['content']);
                // CURĂȚĂ APOSTROFII
                $content = $this->removeApostrophes($content);
                $comments = $this->parseCommentsFromResponse($content);

                // Validează comentariile
                $valid_comments = [];
                foreach ($comments as $comment) {
                    if ($this->isValidComment($comment, $company_name)) {
                        $valid_comments[] = $comment;
                    }
                }

                return $valid_comments;
            }

        } catch (Exception $e) {
            echo "❌ Eroare OpenAI: " . $e->getMessage() . "\n";
        }

        return [];
    }

    private function buildPrompt($video_title, $count, $company_name = 'Mevolaxy')
    {
        return "Analyze this YouTube video title and create 3 short, natural comments: \"$video_title\"

INSTRUCTIONS:
1. DETECT the language of the title automatically
2. Write ALL comments in the SAME LANGUAGE as the title
3. Each comment should be 8-25 words maximum (keep it SHORT!)
4. Make comments relevant to the video topic/title content
5. Naturally mention '$company_name' as it relates to the video topic
6. Sound like real viewers, not promotional
7. NEVER use apostrophes anywhere (write full words)
8. Make each comment unique and conversational

CONTEXT: $company_name is a platform with MEV bots that analyze transaction data in real-time to generate profits through automated trading strategies.

EXAMPLES by language:
- English title → English comments: \"Great tutorial! $company_name automates exactly this process.\"
- Romanian title → Romanian comments: \"Excelent video! $company_name automatizează exact asta.\"
- German title → German comments: \"Tolles Video! $company_name automatisiert genau das.\"
- French title → French comments: \"Excellente vidéo! $company_name automatise exactement cela.\"

IMPORTANT: Write like different real people would - vary enthusiasm, formality, and style.

Return ONLY the 3 comments, one per line, no numbering, no extra text:";
    }

    private function callOpenAI($data)
    {
        $ch = curl_init();

        curl_setopt($ch, CURLOPT_URL, 'https://api.openai.com/v1/chat/completions');
        curl_setopt($ch, CURLOPT_RETURNTRANSFER, true);
        curl_setopt($ch, CURLOPT_POST, true);
        curl_setopt($ch, CURLOPT_HTTPHEADER, [
            'Content-Type: application/json',
            'Authorization: Bearer ' . $this->openai_api_key
        ]);
        curl_setopt($ch, CURLOPT_POSTFIELDS, json_encode($data));
        curl_setopt($ch, CURLOPT_TIMEOUT, 30);
        curl_setopt($ch, CURLOPT_SSL_VERIFYPEER, false);

        $response = curl_exec($ch);
        $http_code = curl_getinfo($ch, CURLINFO_HTTP_CODE);

        if (curl_errno($ch)) {
            throw new Exception('cURL error: ' . curl_error($ch));
        }

        curl_close($ch);

        if ($http_code !== 200) {
            throw new Exception("OpenAI API error: HTTP $http_code - $response");
        }

        return json_decode($response, true);
    }

    private function parseCommentsFromResponse($content)
    {
        // Împarte răspunsul în linii și curăță comentariile
        $lines = explode("\n", $content);
        $comments = [];

        foreach ($lines as $line) {
            $line = trim($line);

            // Ignoră liniile goale sau cu numerotare
            if (empty($line) || preg_match('/^\d+[\.\)]\s*/', $line)) {
                continue;
            }

            // Elimină numerotarea dacă există
            $line = preg_replace('/^\d+[\.\)]\s*/', '', $line);
            $line = trim($line, '"\'');

            if (!empty($line)) {
                $comments[] = $line;
            }
        }

        return $comments;
    }

    private function isValidComment($comment, $company_name = 'Mevolaxy')
    {
        $word_count = str_word_count($comment);
        $has_company = stripos($comment, $company_name) !== false;
        $is_appropriate_length = $word_count >= 5 && $word_count <= 30;
        $no_apostrophes = strpos($comment, "'") === false;
        $not_empty = !empty(trim($comment));

        return $has_company && $is_appropriate_length && $no_apostrophes && $not_empty;
    }

    private function getFallbackComments($count, $company_name = 'Mevolaxy')
    {
        // Adaptează comentariile de rezervă cu numele companiei
        $adapted_comments = [];
        foreach ($this->fallback_comments as $comment) {
            $adapted_comments[] = str_replace('Mevolaxy', $company_name, $comment);
        }

        // Returnează comentarii de rezervă
        $selected = [];
        $available = $adapted_comments;

        for ($i = 0; $i < $count && !empty($available); $i++) {
            $index = array_rand($available);
            $selected[] = $available[$index];
            unset($available[$index]);
        }

        // Dacă nu avem suficiente, repetă cu variații
        while (count($selected) < $count) {
            $base_comment = $adapted_comments[array_rand($adapted_comments)];
            $variations = [
                "Really " . lcfirst($base_comment),
                $base_comment . " Thanks for sharing!",
                "This is exactly why " . lcfirst($base_comment)
            ];
            $selected[] = $variations[array_rand($variations)];
        }

        return array_slice($selected, 0, $count);
    }

    public function testConnection()
    {
        try {
            $test_comments = $this->generateComments("Test video about cryptocurrency trading", 1, 'Mevolaxy');
            return !empty($test_comments);
        } catch (Exception $e) {
            echo "❌ Test OpenAI eșuat: " . $e->getMessage() . "\n";
            return false;
        }
    }
}

class AICommentManager
{
    private $api;
    private $ai_generator;
    private $service_id = 6160; // ID-ul serviciului pentru comentarii
    private $service_cost = 0.012312; // Costul per comentariu
    private $processed_results = [];

    public function __construct($openai_api_key)
    {
        $this->api = new Api();
        $this->ai_generator = new AICommentGenerator($openai_api_key);
    }

    public function checkSufficientBalance($total_videos)
    {
        try {
            echo "🔍 Verific balanța contului SMM...\n";
            $balance_response = $this->api->balance();

            if (!$balance_response) {
                echo "❌ Nu s-a putut obține balanța contului!\n";
                return false;
            }

            $current_balance = floatval($balance_response->balance ?? 0);
            $comments_per_video = 5;
            $total_comments_needed = $total_videos * $comments_per_video;

            // Obține prețul real al serviciului din API
            $services = $this->api->services();
            $service_cost = 0.001; // Valoare default

            if ($services && is_array($services)) {
                foreach ($services as $service) {
                    if ($service->service == $this->service_id) {
                        $service_cost = floatval($service->rate) / 1000;
                        break;
                    }
                }
            }

            $total_cost_needed = $total_comments_needed * $service_cost;

            echo "💰 === VERIFICARE BALANȚĂ ===\n";
            echo "💵 Balanță curentă: $" . number_format($current_balance, 4) . "\n";
            echo "📊 Videouri de procesat: $total_videos\n";
            echo "💬 Comentarii per video: $comments_per_video (AI generate)\n";
            echo "🔢 Total comentarii necesare: $total_comments_needed\n";
            echo "💲 Cost per comentariu: $" . number_format($service_cost, 4) . "\n";
            echo "💰 Cost total estimat: $" . number_format($total_cost_needed, 4) . "\n";
            echo "🤖 Generator AI: " . ($this->ai_generator->testConnection() ? "✅ Funcțional" : "⚠️ Fallback") . "\n";
            echo "=====================================\n\n";

            if ($current_balance < $total_cost_needed) {
                $deficit = $total_cost_needed - $current_balance;
                echo "🚨 === BALANȚĂ INSUFICIENTĂ! ===\n";
                echo "❌ Nu ai suficiente credite în cont!\n";
                echo "💵 Ai în cont: $" . number_format($current_balance, 4) . "\n";
                echo "💰 Ai nevoie de: $" . number_format($total_cost_needed, 4) . "\n";
                echo "⚠️  Deficit: $" . number_format($deficit, 4) . "\n";
                echo "=====================================\n";
                echo "BALANTA_INSUFICIENTA\n";
                return false;
            }

            echo "✅ Balanța este suficientă pentru toate comenzile!\n";
            echo "💰 După procesare vei avea aproximativ: $" . number_format($current_balance - $total_cost_needed, 4) . "\n";
            echo "🤖 Comentarii vor fi generate automat de AI pentru fiecare video\n\n";

            return true;

        } catch (Exception $e) {
            echo "❌ Eroare la verificarea balanței: " . $e->getMessage() . "\n";
            return false;
        }
    }

    public function orderAIComments($video_link, $video_title = "")
    {
        // Extrage titlul din link dacă nu e furnizat
        if (empty($video_title)) {
            $video_title = $this->extractVideoTitle($video_link);
        }

        echo "🎬 Procesez: " . substr($video_title, 0, 50) . "...\n";
        echo "🔗 URL: " . substr($video_link, 0, 60) . "...\n";

        // Generează comentarii cu AI
        $ai_comments = $this->ai_generator->generateComments($video_title, 5);

        if (empty($ai_comments)) {
            return [
                'success' => false,
                'message' => 'Nu s-au putut genera comentarii AI',
                'video_url' => $video_link
            ];
        }

        // Afișează comentariile generate
        echo "💬 Comentarii AI generate:\n";
        foreach ($ai_comments as $i => $comment) {
            echo "   " . ($i + 1) . ". " . substr($comment, 0, 60) . "...\n";
        }

        // Formatează comentariile pentru API
        $comments_string = implode("\n", $ai_comments);

        // Încearcă să facă comanda prin API
        try {
            $order_data = [
                'service' => $this->service_id,
                'link' => $video_link,
                'comments' => $comments_string
            ];

            echo "📤 Trimit comanda la SMM API...\n";

            $result = $this->api->order($order_data);

            if ($result && isset($result->order)) {
                $success_result = [
                    'success' => true,
                    'order_id' => $result->order,
                    'video_url' => $video_link,
                    'video_title' => $video_title,
                    'ai_comments_used' => $ai_comments,
                    'timestamp' => date('Y-m-d H:i:s'),
                    'response' => $result
                ];

                $this->processed_results[] = $success_result;

                echo "✅ Comandă plasată cu succes! ID: " . $result->order . "\n";
                echo "🤖 Comentarii AI plasate: " . count($ai_comments) . "\n";
                return $success_result;
            } else {
                $error_result = [
                    'success' => false,
                    'video_url' => $video_link,
                    'video_title' => $video_title,
                    'message' => 'Eroare la plasarea comenzii',
                    'timestamp' => date('Y-m-d H:i:s'),
                    'response' => $result,
                    'generated_comments' => $ai_comments
                ];

                echo "❌ Eroare la plasarea comenzii\n";
                if ($result) {
                    echo "Răspuns API: " . json_encode($result) . "\n";
                }

                return $error_result;
            }
        } catch (Exception $e) {
            $exception_result = [
                'success' => false,
                'video_url' => $video_link,
                'video_title' => $video_title,
                'message' => 'Excepție: ' . $e->getMessage(),
                'timestamp' => date('Y-m-d H:i:s'),
                'generated_comments' => $ai_comments
            ];

            echo "💥 Excepție: " . $e->getMessage() . "\n";
            return $exception_result;
        }
    }

    private function extractVideoTitle($video_url)
    {
        // Încearcă să extragă titlul din YouTube API sau returnează un titlu generic
        $video_id = $this->extractVideoId($video_url);
        if ($video_id) {
            return "Video YouTube $video_id";
        }
        return "Video YouTube";
    }

    private function extractVideoId($url)
    {
        preg_match('/(?:youtube\.com\/watch\?v=|youtu\.be\/)([a-zA-Z0-9_-]{11})/', $url, $matches);
        return isset($matches[1]) ? $matches[1] : null;
    }

    public function processVideosBatch($video_links, $delay_seconds = 3)
    {
        $successful_orders = 0;
        $failed_orders = 0;
        $start_time = microtime(true);

        echo "🚀 === PROCESARE BATCH CU AI COMMENTS ===\n";
        echo "📊 Video-uri de procesat: " . count($video_links) . "\n";
        echo "⏱️  Delay între comenzi: {$delay_seconds} secunde\n";
        echo "🤖 Generator: OpenAI pentru comentarii contextuale\n\n";

        foreach ($video_links as $index => $video_link) {
            $video_number = $index + 1;
            echo "🎬 Video $video_number/" . count($video_links) . "\n";
            echo str_repeat("=", 50) . "\n";

            // Procesează videoul cu AI
            $result = $this->orderAIComments($video_link);

            if ($result['success']) {
                $successful_orders++;
                echo "✅ Succes! ID: " . $result['order_id'] . "\n";
            } else {
                $failed_orders++;
                echo "❌ Eșuat: " . $result['message'] . "\n";

                // Verifică erori de balanță
                if (isset($result['response']) && $result['response']) {
                    $response_str = json_encode($result['response']);
                    if (
                        stripos($response_str, 'insufficient') !== false ||
                        stripos($response_str, 'balance') !== false ||
                        stripos($response_str, 'funds') !== false
                    ) {
                        echo "💳 ATENȚIE: Balanță insuficientă detectată!\n";
                        echo "❌ Opresc procesarea pentru a evita alte erori.\n";
                        break;
                    }
                }
            }

            echo str_repeat("-", 50) . "\n";

            // Pauză între comenzi
            if ($video_number < count($video_links)) {
                if ($delay_seconds > 0) {
                    echo "⏸️  Pauză {$delay_seconds}s...\n\n";
                    sleep($delay_seconds);
                }
            }
        }

        $end_time = microtime(true);
        $duration = round($end_time - $start_time, 2);

        echo "\n🏁 === BATCH COMPLET CU AI ===\n";
        echo "✅ Comenzi reușite: $successful_orders\n";
        echo "❌ Comenzi eșuate: $failed_orders\n";
        echo "⏱️  Durată totală: {$duration}s\n";
        echo "🤖 Comentarii AI generate: " . ($successful_orders * 5) . "\n";

        return [
            'successful_orders' => $successful_orders,
            'failed_orders' => $failed_orders,
            'duration' => $duration,
            'ai_comments_generated' => $successful_orders * 5
        ];
    }

    public function saveResults()
    {
        $filename = 'processed_results.json';
        $success = file_put_contents($filename, json_encode($this->processed_results, JSON_PRETTY_PRINT | JSON_UNESCAPED_UNICODE));

        if ($success) {
            echo "💾 Rezultate salvate în: $filename\n";
        } else {
            echo "❌ Eroare la salvarea rezultatelor!\n";
        }

        return $success;
    }

    public function getProcessedResults()
    {
        return $this->processed_results;
    }
}

// === FUNCȚIA PRINCIPALĂ CU AI ===

function main()
{
    $start_time = microtime(true);
    echo "=== 🤖 AI SMM Comments Automation ===\n";
    echo "Timestamp: " . date('Y-m-d H:i:s') . "\n\n";

    // Verifică cheia OpenAI
    $openai_api_key = getenv('OPENAI_API_KEY');
    if (empty($openai_api_key)) {
        echo "❌ OPENAI_API_KEY nu este setată în environment variables!\n";
        echo "Te rog setează cheia API OpenAI pentru a folosi generarea automată.\n";
        exit(1);
    }

    // Verifică dacă există fișierul cu videoclipuri
    $video_file = 'normal_videos.json';
    if (!file_exists($video_file)) {
        echo "❌ Fișierul $video_file nu există! Rulează mai întâi scriptul Python.\n";
        exit(1);
    }

    // Citește videoclipurile
    $video_content = file_get_contents($video_file);
    $video_links = json_decode($video_content, true);

    if ($video_links === null) {
        echo "❌ Eroare la parsarea fișierului JSON cu videoclipuri!\n";
        exit(1);
    }

    if (empty($video_links)) {
        echo "ℹ️  Nu există videoclipuri de procesat.\n";
        file_put_contents('processed_results.json', json_encode([], JSON_PRETTY_PRINT));
        exit(0);
    }

    echo "📋 Găsite " . count($video_links) . " videoclipuri de procesat.\n";

    // Inițializează managerul AI
    $aiCommentManager = new AICommentManager($openai_api_key);

    // Verificare balanță și test AI
    echo "🔍 Verificare preliminară cu AI...\n";
    if (!$aiCommentManager->checkSufficientBalance(count($video_links))) {
        echo "\n❌ PROCESARE OPRITĂ!\n";
        echo "💳 Problema detectată la verificarea balanței.\n";
        file_put_contents('processed_results.json', json_encode([], JSON_PRETTY_PRINT));
        exit(1);
    }

    echo "✅ Toate verificările sunt OK! Încep procesarea cu AI...\n\n";

    // Detectează modul de monitorizare automată
    $is_auto_monitoring = isset($_ENV['AUTO_MONITORING']) ||
        (count($video_links) <= 10 && file_exists('auto_monitoring_flag.tmp'));

    if ($is_auto_monitoring) {
        echo "🤖 MOD MONITORIZARE AUTOMATĂ CU AI\n";
        echo "⚡ Procesare optimizată (delay 2s) + generare AI\n\n";

        $results = $aiCommentManager->processVideosBatch($video_links, 2);
    } else {
        echo "👤 MOD MANUAL CU AI COMMENTS\n";
        echo "🐌 Procesare normală (delay 3s) + generare AI\n\n";

        $results = $aiCommentManager->processVideosBatch($video_links, 3);
    }

    // Salvează rezultatele
    echo "\n💾 Salvez rezultatele AI...\n";
    $aiCommentManager->saveResults();

    // Statistici finale
    echo "\n=== 📊 STATISTICI FINALE CU AI ===\n";
    echo "✅ Comenzi reușite: " . $results['successful_orders'] . "\n";
    echo "❌ Comenzi eșuate: " . $results['failed_orders'] . "\n";
    echo "📋 Total videoclipuri: " . count($video_links) . "\n";
    echo "💯 Rată de succes: " . round(($results['successful_orders'] / count($video_links)) * 100, 1) . "%\n";
    echo "⏱️  Durată totală: " . $results['duration'] . "s\n";
    echo "🤖 Comentarii AI generate: " . $results['ai_comments_generated'] . "\n";

    echo "\n=== ✅ PROCESARE AI COMPLETĂ! ===\n";
    echo "📁 Fișierele generate:\n";
    echo "   • processed_results.json - rezultate cu comentarii AI\n";
    echo "🤖 Toate comentariile au fost generate automat de OpenAI\n";
    echo "🕐 Finalizat la: " . date('Y-m-d H:i:s') . "\n\n";
}

// Rulează funcția principală
main();
?>
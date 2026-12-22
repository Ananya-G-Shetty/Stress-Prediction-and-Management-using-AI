// ============================================
// CARTOON FEMALE AI VOICE GUIDE ASSISTANT (ARIA)
// ============================================
(function () {
    document.addEventListener('DOMContentLoaded', initAiGuideBot);

    function initAiGuideBot() {
        const dock = document.getElementById('aiBotDock');
        const bubble = document.getElementById('aiBotBubble');
        const textEl = document.getElementById('aiBotText');
        const progressEl = document.getElementById('aiBotProgress');
        const charBtn = document.getElementById('aiBotCharacter');
        const playPauseBtn = document.getElementById('botPlayPauseBtn');
        const prevBtn = document.getElementById('botPrevBtn');
        const nextBtn = document.getElementById('botNextBtn');
        const stopBtn = document.getElementById('botStopBtn');
        const fromCursorBtn = document.getElementById('botFromCursorBtn');
        const movePosBtn = document.getElementById('botMovePosBtn');
        const toggleBubbleBtn = document.getElementById('botToggleBubbleBtn');
        const hideBubbleBtn = document.getElementById('botHideBubbleBtn');

        if (!dock || !textEl || !charBtn) return;

        const synth = window.speechSynthesis || null;
        let selectedVoice = null;
        let guideItems = [];
        let currentIndex = 0;
        let cursorHoveredEl = null;
        let state = 'idle'; // 'idle' | 'speaking' | 'paused'
        let speechToken = 0;
        let isDragging = false;
        let dragMoved = false;

        // ------------------------------------------
        // 1. Cartoon Female Voice Selection
        // ------------------------------------------
        function pickFemaleVoice() {
            if (!synth) return null;
            const voices = synth.getVoices() || [];
            if (!voices.length) return null;

            const femaleKeywords = [
                'zira', 'heera', 'neerja', 'aria', 'jenny', 'samantha', 'victoria',
                'karen', 'tessa', 'moira', 'susan', 'hazel', 'libby', 'sonia',
                'female', 'woman', 'google uk english female', 'google us english', 'natural'
            ];
            const enVoices = voices.filter(v => (v.lang || '').toLowerCase().startsWith('en'));
            const pool = enVoices.length ? enVoices : voices;

            for (const kw of femaleKeywords) {
                const match = pool.find(v => v.name.toLowerCase().includes(kw));
                if (match) return match;
            }
            return pool[0] || voices[0];
        }

        if (synth) {
            selectedVoice = pickFemaleVoice();
            if (typeof synth.onvoiceschanged !== 'undefined') {
                synth.onvoiceschanged = () => {
                    selectedVoice = pickFemaleVoice();
                };
            }
        }

        // ------------------------------------------
        // 2. Collect Guide Items & Cursor Pointing
        // ------------------------------------------
        function collectGuideItems() {
            const all = Array.from(document.querySelectorAll('[data-bot-guide]'));
            // Only include visible elements (e.g. active North/South diet panel, open tabs)
            guideItems = all.filter(el => {
                if (el.offsetParent === null) return false;
                const hiddenPanel = el.closest('.diet-panel:not(.active), .weekly-tab-panel:not(.active)');
                return !hiddenPanel;
            });

            guideItems.forEach((el, idx) => {
                el.setAttribute('data-bot-idx', String(idx));
                if (!el.dataset.botBound) {
                    el.dataset.botBound = '1';
                    el.addEventListener('mouseenter', () => {
                        cursorHoveredEl = el;
                        el.classList.add('bot-cursor-target');
                    });
                    el.addEventListener('mouseleave', () => {
                        el.classList.remove('bot-cursor-target');
                    });
                    el.addEventListener('click', (e) => {
                        if (e.target.closest('a, button, input, select, textarea, iframe, label')) return;
                        const items = collectGuideItems();
                        const clickedIdx = items.indexOf(el);
                        if (clickedIdx >= 0) {
                            startFromIndex(clickedIdx);
                        }
                    });
                }
            });

            updateControlsVisibility();
            return guideItems;
        }

        function getSpeechText(el) {
            if (!el) return 'How can I help you?';
            const custom = el.getAttribute('data-bot-speech');
            if (custom && custom.trim()) return custom.trim();
            return (el.innerText || '').replace(/\s+/g, ' ').trim();
        }

        // ------------------------------------------
        // 3. UI State & Speech Bubble Updates
        // ------------------------------------------
        function setBubbleCollapsed(collapsed) {
            if (!bubble) return;
            bubble.classList.toggle('collapsed', collapsed);
            dock.classList.toggle('bubble-collapsed', collapsed);
            if (toggleBubbleBtn) {
                toggleBubbleBtn.textContent = '💬';
                toggleBubbleBtn.title = 'Show text box';
            }
            updateBubblePlacement();
        }

        function setBubbleText(msg, progressTxt) {
            textEl.textContent = msg;
            if (progressEl) {
                progressEl.textContent = progressTxt || '';
            }
        }

        function clearActiveHighlights() {
            document.querySelectorAll('.bot-speaking-highlight').forEach(el => {
                el.classList.remove('bot-speaking-highlight');
            });
        }

        function updatePlayPauseUI() {
            dock.classList.toggle('speaking', state === 'speaking');
            dock.classList.toggle('paused', state === 'paused');

            if (!playPauseBtn) return;
            if (state === 'speaking') {
                playPauseBtn.innerHTML = '⏸ Pause';
            } else if (state === 'paused') {
                playPauseBtn.innerHTML = '▶ Resume';
            } else {
                playPauseBtn.innerHTML = '▶ Play';
            }
        }

        function updateControlsVisibility() {
            const hasGuide = guideItems.length > 0;
            if (prevBtn) prevBtn.style.display = hasGuide ? 'inline-flex' : 'none';
            if (nextBtn) nextBtn.style.display = hasGuide ? 'inline-flex' : 'none';
            if (fromCursorBtn) fromCursorBtn.style.display = hasGuide ? 'inline-flex' : 'none';
            if (stopBtn) stopBtn.style.display = hasGuide ? 'inline-flex' : 'none';
        }

        // ------------------------------------------
        // 4. Web Speech Engine (Cartoon Female)
        // ------------------------------------------
        function stopSpeaking(resetToGreeting = true) {
            speechToken++;
            state = 'idle';
            if (synth) {
                try { synth.cancel(); } catch (e) {}
            }
            clearActiveHighlights();
            updatePlayPauseUI();
            if (resetToGreeting) {
                setBubbleText('How can I help you?', guideItems.length ? `0 / ${guideItems.length}` : '');
            }
        }

        function speakSingleUtterance(text, onDone) {
            if (!synth) {
                setBubbleText(text, 'Voice unsupported in browser');
                return;
            }
            const myToken = ++speechToken;
            try { synth.cancel(); } catch (e) {}

            const utter = new SpeechSynthesisUtterance(text);
            if (!selectedVoice) selectedVoice = pickFemaleVoice();
            if (selectedVoice) utter.voice = selectedVoice;
            // Cartoon female vocal tone
            utter.pitch = 1.28;
            utter.rate = 0.98;
            utter.volume = 1.0;

            utter.onstart = () => {
                if (myToken !== speechToken) return;
                state = 'speaking';
                updatePlayPauseUI();
            };

            utter.onend = () => {
                if (myToken !== speechToken) return;
                if (typeof onDone === 'function') onDone();
            };

            utter.onerror = (ev) => {
                if (myToken !== speechToken) return;
                // Autoplay before user click raises 'not-allowed' in modern browsers
                if (ev && (ev.error === 'not-allowed' || ev.error === 'interrupted')) {
                    state = 'idle';
                    updatePlayPauseUI();
                    setBubbleText('Tap ▶ Play or click any recommendation to start voice guide!', guideItems.length ? `1 / ${guideItems.length}` : '');
                } else if (typeof onDone === 'function') {
                    onDone();
                }
            };

            state = 'speaking';
            updatePlayPauseUI();
            synth.speak(utter);
        }

        function speakGuideAt(index) {
            const items = collectGuideItems();
            if (!items.length) {
                setBubbleText('How can I help you?', '');
                speakSingleUtterance('How can I help you?', () => {
                    state = 'idle';
                    updatePlayPauseUI();
                    setBubbleText('How can I help you?', '');
                });
                return;
            }

            if (index < 0) index = 0;
            if (index >= items.length) {
                state = 'idle';
                clearActiveHighlights();
                updatePlayPauseUI();
                setBubbleText('All recommendations guided! Click any card or ▶ Play to replay.', `${items.length} / ${items.length}`);
                return;
            }

            currentIndex = index;
            const targetEl = items[currentIndex];
            const speech = getSpeechText(targetEl);

            clearActiveHighlights();
            targetEl.classList.add('bot-speaking-highlight');
            targetEl.scrollIntoView({ behavior: 'smooth', block: 'center' });

            setBubbleText(speech, `${currentIndex + 1} / ${items.length}`);

            speakSingleUtterance(speech, () => {
                if (state === 'speaking') {
                    speakGuideAt(currentIndex + 1);
                }
            });
        }

        function startFromIndex(idx) {
            currentIndex = Math.max(0, idx);
            setBubbleCollapsed(false);
            speakGuideAt(currentIndex);
        }

        function startFromCursor() {
            const items = collectGuideItems();
            if (!items.length) {
                speakGuideAt(0);
                return;
            }
            if (cursorHoveredEl && items.includes(cursorHoveredEl)) {
                startFromIndex(items.indexOf(cursorHoveredEl));
                return;
            }
            // Fallback: pick item closest to viewport center
            const midY = window.innerHeight / 2;
            let bestIdx = 0;
            let bestDist = Infinity;
            items.forEach((el, idx) => {
                const rect = el.getBoundingClientRect();
                const center = rect.top + rect.height / 2;
                const dist = Math.abs(center - midY);
                if (dist < bestDist) {
                    bestDist = dist;
                    bestIdx = idx;
                }
            });
            startFromIndex(bestIdx);
        }

        function togglePlayPause() {
            if (state === 'speaking') {
                state = 'paused';
                if (synth && synth.speaking) {
                    try { synth.pause(); } catch (e) {}
                }
                updatePlayPauseUI();
                return;
            }

            if (state === 'paused') {
                if (synth && synth.paused) {
                    state = 'speaking';
                    try { synth.resume(); } catch (e) {}
                    updatePlayPauseUI();
                    return;
                }
                // Fallback if browser cleared paused utterance
                speakGuideAt(currentIndex);
                return;
            }

            // Idle -> start playing recommendations (or greeting on navigation pages)
            speakGuideAt(currentIndex || 0);
        }

        // ------------------------------------------
        // 5. Button, Keyboard & Diet-Toggle Listeners
        // ------------------------------------------
        if (playPauseBtn) playPauseBtn.addEventListener('click', togglePlayPause);
        if (prevBtn) prevBtn.addEventListener('click', () => startFromIndex(Math.max(0, currentIndex - 1)));
        if (nextBtn) nextBtn.addEventListener('click', () => startFromIndex(Math.min(guideItems.length - 1, currentIndex + 1)));
        if (stopBtn) stopBtn.addEventListener('click', () => { currentIndex = 0; stopSpeaking(true); });
        if (fromCursorBtn) fromCursorBtn.addEventListener('click', startFromCursor);

        charBtn.addEventListener('click', () => {
            if (dragMoved) {
                dragMoved = false;
                return;
            }
            if (state === 'idle') {
                setBubbleCollapsed(false);
            }
            togglePlayPause();
        });

        // Keyboard shortcut 'G' starts speaking from wherever the cursor points
        document.addEventListener('keydown', (e) => {
            if (e.target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)) return;
            if (e.key && e.key.toLowerCase() === 'g' && guideItems.length) {
                e.preventDefault();
                startFromCursor();
            }
        });

        // Re-scan visible items when user toggles North/South Indian diet or Weekly tabs
        document.querySelectorAll('.diet-toggle-btn, .weekly-tab-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                setTimeout(() => collectGuideItems(), 50);
            });
        });

        // ------------------------------------------
        // 6. Flexible Position (Bottom / Side / Drag)
        // ------------------------------------------
        const dockPositions = ['dock-bottom-right', 'dock-mid-right', 'dock-bottom-left'];
        let posIdx = 0;

        function updateBubblePlacement() {
            const rect = dock.getBoundingClientRect();
            const isNearLeft = rect.right < 316;
            const isNearTop = rect.top < 210;
            dock.classList.toggle('bubble-left', isNearLeft);
            dock.classList.toggle('bubble-below', isNearTop);
        }

        function clampDockToViewport() {
            const rect = dock.getBoundingClientRect();
            const pad = 12;
            const maxL = Math.max(pad, window.innerWidth - 88 - pad);
            const maxT = Math.max(pad, window.innerHeight - 88 - pad);
            if (dock.style.left && dock.style.left !== 'auto') {
                const curL = parseFloat(dock.style.left) || rect.left;
                const curT = parseFloat(dock.style.top) || rect.top;
                dock.style.left = `${Math.max(pad, Math.min(maxL, curL))}px`;
                dock.style.top = `${Math.max(pad, Math.min(maxT, curT))}px`;
            }
            updateBubblePlacement();
        }

        function cycleDockPosition() {
            dock.style.left = '';
            dock.style.top = '';
            dock.style.right = '';
            dock.style.bottom = '';
            dock.classList.remove(...dockPositions);
            posIdx = (posIdx + 1) % dockPositions.length;
            const nextPos = dockPositions[posIdx];
            dock.classList.add(nextPos);
            requestAnimationFrame(updateBubblePlacement);
        }

        // Always reset to default bottom-right anchor on load (matches bottom corner default)
        try { localStorage.removeItem('ai_bot_dock_pos'); } catch (e) {}
        dock.style.left = '';
        dock.style.top = '';
        dock.style.right = '';
        dock.style.bottom = '';
        dock.classList.remove(...dockPositions);
        dock.classList.add('dock-bottom-right');
        posIdx = 0;
        requestAnimationFrame(updateBubblePlacement);
        window.addEventListener('resize', clampDockToViewport);

        if (movePosBtn) {
            movePosBtn.addEventListener('click', cycleDockPosition);
        }
        charBtn.addEventListener('dblclick', (e) => {
            e.preventDefault();
            cycleDockPosition();
        });

        if (bubble) {
            setBubbleCollapsed(bubble.classList.contains('collapsed'));
            if (hideBubbleBtn) {
                hideBubbleBtn.addEventListener('click', () => setBubbleCollapsed(true));
            }
            if (toggleBubbleBtn) {
                toggleBubbleBtn.addEventListener('click', () => setBubbleCollapsed(false));
            }
        }

        // Smooth mouse drag keeping avatar strictly within viewport bounds; bubble stays anchored without moving avatar
        let startX = 0, startY = 0, origLeft = 0, origTop = 0;
        charBtn.addEventListener('mousedown', (e) => {
            if (e.button !== 0) return;
            isDragging = true;
            dragMoved = false;
            const rect = dock.getBoundingClientRect();
            startX = e.clientX;
            startY = e.clientY;
            origLeft = rect.left;
            origTop = rect.top;
        });

        document.addEventListener('mousemove', (e) => {
            if (!isDragging) return;
            const dx = e.clientX - startX;
            const dy = e.clientY - startY;
            if (Math.abs(dx) > 5 || Math.abs(dy) > 5) {
                dragMoved = true;
                dock.classList.add('dragging');
                dock.classList.remove(...dockPositions);
                dock.style.right = 'auto';
                dock.style.bottom = 'auto';
                const pad = 12;
                const maxL = Math.max(pad, window.innerWidth - 88 - pad);
                const maxT = Math.max(pad, window.innerHeight - 88 - pad);
                dock.style.left = `${Math.max(pad, Math.min(maxL, origLeft + dx))}px`;
                dock.style.top = `${Math.max(pad, Math.min(maxT, origTop + dy))}px`;
                updateBubblePlacement();
            }
        });

        document.addEventListener('mouseup', () => {
            if (isDragging) {
                isDragging = false;
                dock.classList.remove('dragging');
                clampDockToViewport();
            }
        });

        // ------------------------------------------
        // 7. Page Init: Greeting vs Auto-Guide Post-Prediction
        // ------------------------------------------
        collectGuideItems();

        const isAutoGuidePage = document.querySelector('[data-bot-autoguide="true"]') !== null;
        if (isAutoGuidePage && guideItems.length) {
            // Post-prediction guidance opens bubble automatically and speaks one by one
            setBubbleCollapsed(false);
            setTimeout(() => {
                speakGuideAt(0);
            }, 650);
        } else {
            setBubbleText('How can I help you?', '');
            setBubbleCollapsed(true);
        }
    }
})();

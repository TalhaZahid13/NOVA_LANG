// Helper to pretty print phase name
function prettyPhaseName(p) {
    switch(p) {
        case 'lexical': return 'Lexical Analysis (Tokenize)';
        case 'parsing': return 'Parsing';
        case 'semantic': return 'Semantic Analysis';
        case 'optimization': return 'Optimization';
        case 'codegen': return 'Code Generation';
        case 'execution': return 'Execution';
        default: return p;
    }
}

// Submit handler for the editor form
document.getElementById("codeForm").addEventListener("submit", function(event) {
    event.preventDefault();
    const code = document.getElementById("codeInput").value;
    const phase = document.getElementById("phaseSelect").value;
    const out = document.getElementById("tokensOutput");

    if (phase === "lexical") {
        // Output state ko loading par set karein
        out.innerHTML = '<div class="placeholder-msg">⚡ Tokenizing stream...</div>';
        out.classList.remove('empty-state');

        fetch("/tokenize", {
            method: "POST",
            headers: { "Content-Type": "application/x-www-form-urlencoded" },
            body: `code=${encodeURIComponent(code)}`
        })
        .then(response => {
            if (!response.ok) throw new Error('Network response was not ok');
            return response.json();
        })
        .then(tokens => {
            out.innerHTML = ''; // Clear loading screen
            
            if(tokens.length === 0) {
                out.innerHTML = '<div class="placeholder-msg">No tokens found.</div>';
                return;
            }

            // Loop to render tokens cleanly as flex pills
            tokens.forEach(token => {
                const tokenPill = document.createElement('div');
                tokenPill.className = 'token-pill';

                const ttype = document.createElement('span');
                const safeType = String(token.type).replace(/[^a-zA-Z0-9_\-]/g, '');
                ttype.className = `type tok-${safeType}`;
                ttype.textContent = token.type;

                const tval = document.createElement('span');
                tval.className = 'val';
                tval.textContent = token.value;

                tokenPill.appendChild(ttype);
                tokenPill.appendChild(tval);
                out.appendChild(tokenPill);
            });
        })
        .catch(err => {
            out.innerHTML = `<div class="error-msg" style="color: #ef4444; font-weight: 500;">❌ Error: ${err.message}</div>`;
        });
    } else {
        out.innerHTML = `<div class="placeholder-msg">🛠️ <strong>${prettyPhaseName(phase)}</strong>: Feature Under Construction...</div>`;
    }
});

// Sidebar items control phase selection (Updated from .sidebar-btn to .nav-item)
document.querySelectorAll('.nav-item').forEach(btn => {
    btn.addEventListener('click', () => {
        // Agar button disabled hai to click handle na karein
        if (btn.classList.contains('disabled')) return;

        document.querySelectorAll('.nav-item').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        
        const phase = btn.getAttribute('data-phase');
        const select = document.getElementById('phaseSelect');
        if (select) select.value = phase;

        const out = document.getElementById('tokensOutput');
        if (phase !== 'lexical') {
            out.innerHTML = `<div class="placeholder-msg">🛠️ <strong>${prettyPhaseName(phase)}</strong>: Feature Under Construction...</div>`;
        } else {
            out.innerHTML = `
                <div class="placeholder-msg">
                    <span class="icon">⚡</span>
                    <p>Write some code and click <strong>Compile & Run</strong> to stream tokens.</p>
                </div>`;
        }
    });
});

// Dropdown aur Sidebar sync logic (Agar dropdown se change ho to sidebar update ho)
document.getElementById('phaseSelect').addEventListener('change', (e) => {
    const targetPhase = e.target.value;
    const correspondingNavItem = document.querySelector(`.nav-item[data-phase="${targetPhase}"]`);
    if (correspondingNavItem && !correspondingNavItem.classList.contains('disabled')) {
        correspondingNavItem.click();
    }
});
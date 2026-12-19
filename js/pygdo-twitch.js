"use strict";
window.gdo.twitch = {
    gdo_init: function() {
        const status = document.querySelector('[data-twitch-live]');
        if (!status) return;
        let expiry;
        const update = value => {
            clearTimeout(expiry);
            status.textContent = value || 'Status unavailable';
            expiry = setTimeout(() => { status.textContent = 'Status unavailable'; }, 60000);
        };
        update(status.textContent);
        window.gdo.heartbeat?.subscribe('twitch_live', 15000, update);
    },
};

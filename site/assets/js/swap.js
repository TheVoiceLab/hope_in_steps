(function () {
	'use strict';

	function isCoarsePointer() {
		return window.matchMedia && window.matchMedia('(hover: none), (pointer: coarse)').matches;
	}

	function init() {
		var wrappers = document.querySelectorAll('.image.swap');
		if (!wrappers.length) return;

		var coarse = isCoarsePointer();

		Array.prototype.forEach.call(wrappers, function (el) {
			el.setAttribute('tabindex', '0');
			el.setAttribute('role', 'button');
			el.setAttribute('aria-pressed', 'false');

			var flip = function (ev) {
				var flipped = el.classList.toggle('is-flipped');
				el.setAttribute('aria-pressed', flipped ? 'true' : 'false');
				if (ev) ev.preventDefault();
			};

			el.addEventListener('click', function (ev) {
				if (!coarse) return;
				flip(ev);
			});

			el.addEventListener('keydown', function (ev) {
				if (ev.key === 'Enter' || ev.key === ' ') flip(ev);
			});
		});

		document.addEventListener('click', function (ev) {
			if (!coarse) return;
			Array.prototype.forEach.call(document.querySelectorAll('.image.swap.is-flipped'), function (el) {
				if (!el.contains(ev.target)) {
					el.classList.remove('is-flipped');
					el.setAttribute('aria-pressed', 'false');
				}
			});
		});
	}

	if (document.readyState === 'loading') {
		document.addEventListener('DOMContentLoaded', init);
	} else {
		init();
	}
})();

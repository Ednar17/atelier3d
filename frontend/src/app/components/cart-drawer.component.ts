import { ChangeDetectionStrategy, Component, HostListener, computed, inject } from '@angular/core';
import { RouterLink } from '@angular/router';
import { euro } from '../core/format';
import { ApiService } from '../services/api.service';
import { CartService } from '../services/cart.service';

@Component({
  selector: 'app-cart-drawer',
  imports: [RouterLink],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <aside class="cart-drawer" [class.open]="cart.open()">
      <div class="cart-backdrop" (click)="cart.open.set(false)"></div>
      <div class="cart-panel" role="dialog" aria-label="Panier">
        <header>
          <h2>Panier</h2>
          <button class="link close" (click)="cart.open.set(false)">Fermer</button>
        </header>

        <div class="cart-items">
          @for (item of cart.items(); track item.key; let i = $index) {
            <div class="cart-item">
              <div class="cart-item-main">
                <!-- Interpolation Angular : le nom de fichier est toujours affiché comme du texte, jamais comme du HTML. -->
                <strong>{{ item.name }}</strong>
                <span class="tag">{{ item.order.type === 'print' ? 'Sur mesure' : 'Boutique' }}</span>
                <div class="muted small">{{ item.details }}</div>
                @if (cart.missingFile(item)) {
                  <div class="small file-missing"><strong>Fichier non joint :</strong> rechargez la pièce pour l’envoyer, sinon l’atelier vous la demandera.</div>
                }
              </div>
              <div class="cart-item-side">
                <div class="qty">
                  <button aria-label="Diminuer" (click)="cart.setQty(i, item.order.qty - 1)">−</button>
                  <span class="qty-value">{{ item.order.qty }}</span>
                  <button aria-label="Augmenter" (click)="cart.setQty(i, item.order.qty + 1)">+</button>
                </div>
                <div class="line-total">{{ lineTotal(i) }}</div>
                <button class="link" (click)="cart.remove(i)">Retirer</button>
              </div>
            </div>
          } @empty {
            @if (!cart.placed()) {
              <p class="muted">Votre panier est vide.</p>
            }
          }

          @if (cart.placed(); as order) {
            <div class="cart-msg ok" role="status">
              <strong>Commande enregistrée</strong>
              <p>N° <span class="mono order-id">{{ order.id.slice(0, 8).toUpperCase() }}</span> — total vérifié par le serveur : <strong class="order-total">{{ euro(order.totalCents) }}</strong>.</p>
              @if (order.needsReview) {
                <p>Les pièces sur mesure seront contrôlées à réception du fichier.</p>
              }
              @if (sale()?.paymentEnabled) {
                <p><button class="btn primary pay" (click)="cart.pay()" [disabled]="cart.paying()">Payer en ligne {{ euro(order.totalCents) }}</button></p>
                <p class="small muted">Paiement sur la page sécurisée de notre prestataire. Vous pouvez aussi payer plus tard depuis votre page de suivi.</p>
              } @else {
                <p>La commande est en attente de paiement : l’atelier vous contacte pour le règlement.</p>
              }
              <p><a class="tracking-link" [routerLink]="['/suivi', order.trackingToken]" (click)="cart.open.set(false)">Suivre ma commande</a>
                — gardez ce lien (il vous est aussi envoyé par e-mail), il est personnel.</p>
              @if (cart.uploads().length) {
                <ul class="uploads">
                  @for (u of cart.uploads(); track $index) {
                    <li [attr.data-state]="u.state">
                      @switch (u.state) {
                        @case ('sending') { Envoi de « {{ u.name }} » à l’atelier… }
                        @case ('sent') { « {{ u.name }} » envoyé à l’atelier. }
                        @case ('failed') { « {{ u.name }} » n’a pas pu être envoyé. Votre commande est bien enregistrée : l’atelier vous demandera le fichier par e-mail. }
                        @default { « {{ u.name }} » non joint : l’atelier vous demandera le fichier par e-mail. }
                      }
                    </li>
                  }
                </ul>
              }
            </div>
          }
        </div>

        <footer>
          @if (cart.items().length && sale(); as s) {
            <fieldset class="delivery" id="delivery">
              <legend class="small">Livraison</legend>
              @if (s.pickup) {
                <label class="small"><input type="radio" name="delivery" value="pickup" [checked]="cart.delivery() === 'pickup'" (change)="cart.deliveryChoice.set('pickup')" /> Retrait à l’atelier (gratuit)</label>
              }
              @if (s.shipping) {
                <label class="small"><input type="radio" name="delivery" value="shipping" [checked]="cart.delivery() === 'shipping'" (change)="cart.deliveryChoice.set('shipping')" /> Envoi{{ s.freeShippingOverCents ? ' (offert dès ' + euro(s.freeShippingOverCents) + ')' : '' }}</label>
              }
            </fieldset>
            @if (cart.delivery() === 'shipping') {
              <div class="address" id="address">
                <input class="ship-name" type="text" autocomplete="shipping name" maxlength="120" placeholder="Nom du destinataire" aria-label="Nom du destinataire" [value]="cart.address().name" (input)="cart.setAddress('name', $any($event.target).value)" />
                <input class="ship-line1" type="text" autocomplete="shipping address-line1" maxlength="200" placeholder="Adresse" aria-label="Adresse" [value]="cart.address().line1" (input)="cart.setAddress('line1', $any($event.target).value)" />
                <input class="ship-line2" type="text" autocomplete="shipping address-line2" maxlength="200" placeholder="Complément (facultatif)" aria-label="Complément d’adresse" [value]="cart.address().line2" (input)="cart.setAddress('line2', $any($event.target).value)" />
                <div class="row">
                  <input class="ship-postcode" type="text" autocomplete="shipping postal-code" maxlength="16" placeholder="Code postal" aria-label="Code postal" [value]="cart.address().postcode" (input)="cart.setAddress('postcode', $any($event.target).value)" />
                  <input class="ship-city" type="text" autocomplete="shipping address-level2" maxlength="80" placeholder="Ville" aria-label="Ville" [value]="cart.address().city" (input)="cart.setAddress('city', $any($event.target).value)" />
                </div>
              </div>
            }
          }
          @if (cart.quote(); as q) {
            <div class="row small cart-items-total"><span>Articles</span><span>{{ euro(q.itemsCents) }}</span></div>
            @if (q.deliveryMode === 'shipping') {
              <div class="row small cart-shipping"><span>Envoi (≈ {{ q.weightGrams }} g)</span><span>{{ q.shippingCents ? euro(q.shippingCents) : 'offert' }}</span></div>
            }
            @if (q.vat.mode === 'rate') {
              <div class="row small cart-vat"><span>dont TVA {{ q.vat.rate }} % (HT {{ euro(q.vat.htCents) }})</span><span>{{ euro(q.vat.vatCents) }}</span></div>
            } @else {
              <p class="muted small cart-vat-mention">{{ q.vat.mention }}</p>
            }
          }
          @if (cart.quote(); as q) {
            <p class="muted small cart-lead">Délai estimé : {{ q.leadDays }} jours ouvrés après paiement (estimation).</p>
          }
          <div class="row">
            <span>Total</span>
            <strong class="cart-total">{{ cart.quote() ? euro(cart.quote()!.totalCents) : cart.items().length ? '…' : euro(0) }}</strong>
          </div>
          @if (cart.items().length) {
            <label class="field small" for="order-email">Votre e-mail, pour vous recontacter
              <input id="order-email" type="email" autocomplete="email" inputmode="email" maxlength="254" required
                     [value]="cart.email()" (input)="cart.email.set($any($event.target).value)" />
            </label>
            <label class="field small" for="order-name">Votre nom (facultatif)
              <input id="order-name" type="text" autocomplete="name" maxlength="120"
                     [value]="cart.name()" (input)="cart.name.set($any($event.target).value)" />
            </label>
            <p class="muted small contact-note">Ces informations servent uniquement à vous recontacter au sujet de cette commande
              (<a routerLink="/confidentialite" (click)="cart.open.set(false)">confidentialité</a>).</p>
          }
          <button class="btn primary checkout" [disabled]="!cart.quote() || cart.busy() || !cart.emailValid() || (cart.delivery() === 'shipping' && !cart.addressValid())" (click)="cart.checkout()">Valider la commande</button>
          @if (cart.error()) {
            <p class="cart-msg bad small" role="alert">{{ cart.error() }}</p>
          }
        </footer>
      </div>
    </aside>
  `,
})
export class CartDrawerComponent {
  cart = inject(CartService);
  private api = inject(ApiService);
  sale = computed(() => this.api.config()?.sale);
  euro = euro;

  /** Montant de la ligne tel que calculé par le serveur (« … » en attendant sa réponse). */
  lineTotal(index: number): string {
    const quote = this.cart.quote();
    return quote && quote.lines.length === this.cart.items().length ? euro(quote.lines[index].totalCents) : '…';
  }

  @HostListener('document:keydown.escape')
  close(): void {
    this.cart.open.set(false);
  }
}
